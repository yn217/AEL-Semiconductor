"""PRD-003: many-to-many link reconciliation over the real sync_fifo project."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
from unittest import mock
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import evidence
import link_reconciliation
import model_loader

FIFO = ROOT / "examples/sync_fifo"


def project_copy(tmp):
    return shutil.copytree(FIFO, Path(tmp) / "p", ignore=shutil.ignore_patterns(".sael-cache", "__pycache__"))


def expected_counts():
    """Independent count straight from the trace JSON files."""
    traces = [json.loads(p.read_text("utf8")) for p in (FIFO / ".sael/traces").glob("*.json")]
    req = {t["from"]["id"] for t in traces if t["relation"] == "verified_by"}
    patterns = {t["to"]["id"] for t in traces if t["relation"] == "verified_by"}
    sva = {(r, t["id"]) for t in traces if t["relation"] == "observed_by" and t["to"]["id"] == "ART-SVA"
           for r in {v["from"]["id"] for v in traces if v["relation"] == "verified_by" and v["to"]["id"] == t["from"]["id"]}}
    return req, patterns, sva


def raw_records(root):
    recs = {}
    for p in (root / ".sael").rglob("*.json"):
        data = json.loads(p.read_text("utf8"))
        if isinstance(data, dict) and "kind" in data and "id" in data:
            recs[data["id"]] = data
    return recs


def raw_links(recs):
    """Independent (requirement, category, target) set computed directly from raw JSON records."""
    cats = {"spec": "spec", "rtl": "rtl", "sva": "sva", "checker": "checker", "test": "checker", "coverage": "coverage"}
    traces = [r for r in recs.values() if r["kind"] == "Trace"]
    verifiers = defaultdict(set)
    links = set()
    for t in traces:
        if t["relation"] == "verified_by" and recs.get(t["from"]["id"], {}).get("kind") == "Requirement":
            verifiers[t["to"]["id"]].add(t["from"]["id"])
            dst = recs.get(t["to"]["id"], {})
            if dst.get("kind") == "VerificationPattern":
                links.add((t["from"]["id"], "pattern", t["to"]["id"]))
            elif dst.get("kind") == "Artifact" and dst.get("artifactKind") in cats:
                links.add((t["from"]["id"], cats[dst["artifactKind"]], t["to"]["id"]))
    for t in traces:
        if t["relation"] == "evidenced_by" and recs.get(t["to"]["id"], {}).get("kind") == "EvidenceRun":
            links.update((q, "result", t["to"]["id"]) for q in verifiers[t["from"]["id"]])
    for r in recs.values():
        if r["kind"] == "Requirement":
            for a in r.get("sourceAnchors", []):
                art = recs[recs[a]["artifact"]]
                if art["artifactKind"] in cats:
                    links.add((r["id"], cats[art["artifactKind"]], art["id"]))
    for t in traces:
        src, art = recs.get(t["from"]["id"], {}), recs.get(t["to"]["id"], {})
        if t["relation"] == "implemented_by" and src.get("kind") == "Requirement" and art.get("artifactKind") in cats:
            links.add((src["id"], cats[art["artifactKind"]], art["id"]))
        if t["relation"] in ("observed_by", "realized_by") and src.get("kind") == "VerificationPattern" \
                and art.get("artifactKind") in cats:
            links.update((q, cats[art["artifactKind"]], art["id"]) for q in verifiers[src["id"]])
    for run in recs.values():
        if run["kind"] == "EvidenceRun":
            for res in run.get("results", []):
                links.update((q, "result", run["id"]) for q in verifiers[res["patternId"]])
            for cov in run.get("coverageMeasurements", []):
                links.add((cov["requirementId"], "coverage", cov["artifactId"]))
    return links


def write_trace(root, tid, src, relation, dst, anchors=()):
    (root / ".sael/traces" / (tid + ".json")).write_text(json.dumps(dict(
        schemaVersion=1, kind="Trace", id=tid, title=tid, revision=1, lifecycle="draft", owner="fixture",
        **{"from": src}, relation=relation, to=dict(id=dst),
        anchors=[dict(anchorId=a, role="check", order=i) for i, a in enumerate(anchors)],
        role="verification", rationale="fixture", scope=["default"], origin="manual")), "utf8")


def write_range_artifact(root, aid, kind, path, line):
    data = (line + "\n").encode()
    (root / path).parent.mkdir(exist_ok=True)
    (root / path).write_bytes(data)
    (root / ".sael/artifacts" / (aid + ".json")).write_text(json.dumps(dict(
        schemaVersion=1, kind="Artifact", id=aid, title=aid, revision=1, lifecycle="draft", owner="fixture",
        artifactKind=kind, path=path, contentHash=hashlib.sha256(data).hexdigest(), profiles=["default"])), "utf8")
    (root / ".sael/anchors" / ("ANC-" + aid + ".json")).write_text(json.dumps(dict(
        schemaVersion=1, kind="Anchor", id="ANC-" + aid, title="ANC-" + aid, revision=1, lifecycle="draft",
        owner="fixture", artifact=aid, anchorKind="range",
        locator=dict(type="range", textHash=hashlib.sha256(line.encode()).hexdigest()),
        snapshot=dict(contentHash=hashlib.sha256(data).hexdigest(),
                      span=dict(startLine=1, startColumn=1, endLine=1, endColumn=len(line) + 1)))), "utf8")
    return "ANC-" + aid


def link_triples(report):
    return {(link["requirement"], link["category"], link["target"]) for link in report["links"]}


def verified_requirements(recs, pid):
    return {t["from"]["id"] for t in recs.values() if t["kind"] == "Trace" and t["relation"] == "verified_by"
            and t["to"]["id"] == pid and recs.get(t["from"]["id"], {}).get("kind") == "Requirement"}


def assert_link_versions(test, report, recs):
    test.assertTrue(report["links"])
    for link in report["links"]:
        target = recs[link["target"]]
        test.assertEqual(link["targetRevision"], target["revision"], link)
        if "contentHash" in target:
            test.assertEqual(link["targetContentHash"], target["contentHash"], link)


class ReconcileTest(unittest.TestCase):
    def test_duplicate_anchor_does_not_validate_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = project_copy(tmp)
            path = root / '.sael/traces/TR-CP-003-01-CP-01.json'
            trace = json.loads(path.read_text(encoding='utf8'))
            trace['anchors'].append(dict(trace['anchors'][0], order=999))
            path.write_text(json.dumps(trace), encoding='utf8')
            model = model_loader.load(root)
            self.assertNotIn(trace['id'], model.valid_traces)
            self.assertFalse(any(edge[3] == trace['id'] for edge in link_reconciliation._edges(model)[0]))
            self.assertTrue(any(d['entityId'] == trace['id'] and d['message'] == 'Duplicate trace anchor'
                                for d in model.diagnostics))

    def test_reverse_requirements_are_unique_across_multiple_link_paths(self):
        model = model_loader.load(FIFO)
        edges, problems, unlinked = link_reconciliation._edges(model)
        req, category, target, _, anchors, version = edges[0]
        edges.append((req, category, target, 'ADDITIONAL-PATH', anchors, version))
        with mock.patch.object(link_reconciliation, '_edges', return_value=(edges, problems, unlinked)):
            report = link_reconciliation.reconcile(model)
        reverse = report['reverseOf'][f'{target}|{category}']
        self.assertEqual(reverse.count(req), 1)

    def test_counts_and_reverse_match_records(self):
        model = model_loader.load(FIFO)
        report = link_reconciliation.reconcile(model)
        self.assertTrue(report["consistent"], report["problems"])
        self.assertEqual(report["forward"], report["reverse"])
        req, patterns, sva = expected_counts()
        self.assertEqual(report["distinctTargets"]["pattern"], len(patterns))
        self.assertEqual(report["counts"]["sva"], len(sva))
        self.assertEqual(report["distinctTargets"]["sva"], 1)
        self.assertEqual(report["distinctTargets"]["rtl"], 1)
        self.assertEqual(report["distinctTargets"]["spec"], 1)
        self.assertEqual({r for r, _ in sva}, set(report["reverseOf"]["ART-SVA|sva"]))
        self.assertEqual(report["distinctTargets"]["coverage"], 0)
        self.assertEqual(report["counts"]["result"], 0)
        self.assertIn("ART-SVA", report["manyToMany"]["targetsWithMultipleRequirements"])
        self.assertTrue(report["manyToMany"]["requirementsWithMultipleTargets"])

    def test_removed_anchor_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = project_copy(tmp)
            (root / ".sael/anchors/ANC-SVA-A-FULL-REJECT.json").unlink()
            report = link_reconciliation.reconcile(model_loader.load(root))
            self.assertFalse(report["consistent"])
            self.assertTrue(report["problems"])

    def test_removed_trace_drops_count(self):
        base = link_reconciliation.reconcile(model_loader.load(FIFO))
        with tempfile.TemporaryDirectory() as tmp:
            root = project_copy(tmp)
            (root / ".sael/traces/TR-RTL-003-A.json").unlink()
            report = link_reconciliation.reconcile(model_loader.load(root))
            self.assertEqual(report["counts"]["rtl"], base["counts"]["rtl"] - 1)

    def test_all_categories_match_raw_records(self):
        report = link_reconciliation.reconcile(model_loader.load(FIFO))
        recs = raw_records(FIFO)
        got = {(link["requirement"], link["category"], link["target"]) for link in report["links"]}
        self.assertEqual(got, raw_links(recs))
        self.assertTrue({"spec", "rtl", "pattern", "sva", "checker"} <= {c for _, c, _ in got})
        verified = [r for r in recs.values() if r["kind"] == "Trace" and r["relation"] == "verified_by"
                    and recs.get(r["from"]["id"], {}).get("kind") == "Requirement"]
        self.assertEqual(report["counts"]["pattern"], len(verified))
        self.assertEqual(report["distinctTargets"]["checker"], len({t for _, c, t in got if c == "checker"}))

    def test_coverage_definition_trace_is_rejected_by_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = project_copy(tmp)
            data = b"covergroup cg_fifo;\n"
            (root / "verif").mkdir(exist_ok=True)
            (root / "verif/coverage_def.txt").write_bytes(data)
            (root / ".sael/artifacts/ART-COV-DEF.json").write_text(json.dumps(dict(
                schemaVersion=1, kind="Artifact", id="ART-COV-DEF", title="ART-COV-DEF", revision=1, lifecycle="draft",
                owner="fixture", artifactKind="coverage", path="verif/coverage_def.txt",
                contentHash=hashlib.sha256(data).hexdigest(), profiles=["default"])), "utf8")
            (root / ".sael/traces/TR-COVDEF-FIFO-003-A.json").write_text(json.dumps(dict(
                schemaVersion=1, kind="Trace", id="TR-COVDEF-FIFO-003-A", title="TR-COVDEF-FIFO-003-A", revision=1,
                lifecycle="draft", owner="fixture", **{"from": dict(id="REQ-FIFO-003-A")}, relation="implemented_by",
                to=dict(id="ART-COV-DEF"), anchors=[], role="implementation", rationale="fixture", scope=["default"],
                origin="manual")), "utf8")
            report = link_reconciliation.reconcile(model_loader.load(root))
            self.assertFalse(report["consistent"])
            self.assertIn("MODEL-TRC-002", {p["code"] for p in report["problems"]})

    def test_link_target_versions_match_raw_records(self):
        report = link_reconciliation.reconcile(model_loader.load(FIFO))
        recs = raw_records(FIFO)
        self.assertTrue(report["links"])
        for link in report["links"]:
            target = recs[link["target"]]
            self.assertEqual(link["targetRevision"], target["revision"], link)
            if "contentHash" in target:
                self.assertEqual(link["targetContentHash"], target["contentHash"], link)

    def test_missing_pattern_in_reverse_walk_is_reported(self):
        model = model_loader.load(FIFO)
        full = link_reconciliation._reverse_from_targets(model)
        missing = next(k for k in full if k[1] == "pattern")
        with mock.patch.object(link_reconciliation, "_reverse_from_targets", return_value=full - {missing}):
            report = link_reconciliation.reconcile(model)
        self.assertFalse(report["consistent"])
        self.assertTrue(any(p["code"] == "REVERSE-MISSING" and p["requirement"] == missing[0]
                            and p["target"] == missing[2] for p in report["problems"]), report["problems"])

    def test_extra_pattern_in_reverse_walk_is_reported(self):
        model = model_loader.load(FIFO)
        full = link_reconciliation._reverse_from_targets(model)
        extra = ("REQ-FIFO-NOPE", "pattern", "VP-FIFO-003-01")
        with mock.patch.object(link_reconciliation, "_reverse_from_targets", return_value=full | {extra}):
            report = link_reconciliation.reconcile(model)
        self.assertFalse(report["consistent"])
        self.assertIn("FORWARD-MISSING", {p["code"] for p in report["problems"]})


class ResultAndCoverageLinkTest(unittest.TestCase):
    """Fixture with a real imported EvidenceRun and coverage artifact; expectations come from raw JSON."""
    REQS = ("REQ-FIFO-003-A", "REQ-FIFO-003-B")

    def build(self, cov_hash=None, req_ids=REQS):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = project_copy(tmp.name)
        log, cov = b"CP-01: fixture log\n", b"bins 3/4\n"
        (self.root / "verif/result.log").write_bytes(log)
        (self.root / "verif/coverage.txt").write_bytes(cov)
        self.cov_sha = hashlib.sha256(cov).hexdigest()
        for aid, kind, path, data in (("ART-LOG", "log", "verif/result.log", log), ("ART-COV", "coverage", "verif/coverage.txt", cov)):
            (self.root / ".sael/artifacts" / (aid + ".json")).write_text(json.dumps(dict(
                schemaVersion=1, kind="Artifact", id=aid, title=aid, revision=1, lifecycle="draft", owner="fixture",
                artifactKind=kind, path=path, contentHash=hashlib.sha256(data).hexdigest(), profiles=["default"])), "utf8")
        model = model_loader.load(self.root)
        manifest = self.tmp / "run.json"
        manifest.write_text(json.dumps(dict(
            kind="EvidenceRun", schemaVersion=1, id="EV-R1", revision=1, runId="R1", title="Fixture", owner="fixture",
            lifecycle="draft", profileId="default", tool=dict(name="fixture-sim", version="1"), seed=1,
            startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z", provenance="imported",
            artifacts=["ART-LOG", "ART-COV"],
            results=[dict(patternId="VP-FIFO-003-01", checkpointId="CP-01", artifactId="ART-LOG", reason="fixture", status="pass")],
            coverageMeasurements=[dict(id="COV-" + q, requirementId=q, artifactId="ART-COV", contentHash=self.cov_sha,
                                       metric="bins", covered=3, total=4) for q in req_ids],
            inputs=dict(evidence.input_digests(model), commandDigest="0" * 64))), "utf8")
        evidence.import_manifest(model, manifest, False)
        return model_loader.load(self.root)

    def raw(self, folder):
        return [json.loads(p.read_text("utf8")) for p in (self.root / ".sael" / folder).glob("*.json")]

    def test_result_and_coverage_links_match_raw_records(self):
        report = link_reconciliation.reconcile(self.build())
        self.assertTrue(report["consistent"], report["problems"])
        traces = self.raw("traces")
        run = next(r for r in self.raw("evidence") if r["id"] == "EV-R1")
        verifiers = {t["from"]["id"] for t in traces if t["relation"] == "verified_by" and t["to"]["id"] == "VP-FIFO-003-01"}
        self.assertTrue(set(self.REQS) <= verifiers)
        self.assertEqual(report["distinctTargets"]["result"], 1)
        self.assertEqual(report["counts"]["result"], len(verifiers))
        self.assertEqual(report["distinctTargets"]["coverage"], 1)
        self.assertEqual(report["counts"]["coverage"], len(run["coverageMeasurements"]))
        self.assertEqual(set(report["reverseOf"]["ART-COV|coverage"]), set(self.REQS))
        self.assertEqual(set(report["reverseOf"]["EV-R1|result"]), verifiers)
        self.assertIn("ART-COV", report["manyToMany"]["targetsWithMultipleRequirements"])
        self.assertIn("EV-R1", report["manyToMany"]["targetsWithMultipleRequirements"])

    def test_coverage_version_mismatch_is_reported(self):
        self.build()
        path = self.root / ".sael/artifacts/ART-COV.json"
        data = json.loads(path.read_text("utf8"))
        data["contentHash"] = "f" * 64
        path.write_text(json.dumps(data), "utf8")
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertFalse(report["consistent"])
        self.assertIn("VERSION-MISMATCH", {p["code"] for p in report["problems"]})

    def test_coverage_for_unknown_requirement_is_rejected_at_import(self):
        with self.assertRaisesRegex(ValueError, "Invalid coverage measurement"):
            self.build(req_ids=("REQ-NOPE",))

    def test_coverage_requirement_removed_after_import_is_reported(self):
        self.build()
        (self.root / ".sael/requirements/REQ-FIFO-003-B.json").unlink()
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertFalse(report["consistent"])
        self.assertIn("TARGET-MISSING", {p["code"] for p in report["problems"]})

    def test_removed_verified_by_trace_drops_result_links(self):
        base = link_reconciliation.reconcile(self.build())
        trace = next(t for t in self.raw("traces")
                     if t["relation"] == "verified_by" and t["to"]["id"] == "VP-FIFO-003-01" and t["from"]["id"] == self.REQS[0])
        (self.root / ".sael/traces" / (trace["id"] + ".json")).unlink()
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertEqual(report["counts"]["result"], base["counts"]["result"] - 1)
        self.assertNotIn(self.REQS[0], report["reverseOf"].get("EV-R1|result", []))

    def bump_pattern_revision(self, pid):
        path = next(p for p in (self.root / ".sael").rglob("*.json") if json.loads(p.read_text("utf8")).get("id") == pid)
        data = json.loads(path.read_text("utf8"))
        data["revision"] += 1
        path.write_text(json.dumps(data), "utf8")

    def mismatch_keys(self, report):
        return {p["via"] for p in report["problems"] if p["code"] == "INPUT-MISMATCH" and p["target"] == "EV-R1"}

    def test_fresh_run_has_no_input_mismatch(self):
        report = link_reconciliation.reconcile(self.build())
        self.assertEqual(self.mismatch_keys(report), set())

    def test_pattern_revision_change_reports_input_mismatch(self):
        self.build()
        self.bump_pattern_revision("VP-FIFO-003-01")
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertFalse(report["consistent"])
        self.assertIn("testDigest", self.mismatch_keys(report))

    def test_rtl_change_reports_input_mismatch(self):
        self.build()
        with (self.root / "rtl/sync_fifo.sv").open("ab") as f:
            f.write(b"\n// changed after run\n")
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertFalse(report["consistent"])
        self.assertIn("rtlDigest", self.mismatch_keys(report))

    def test_tampered_run_inputs_are_reported(self):
        self.build()
        path = next(p for p in (self.root / ".sael/evidence").glob("*.json") if json.loads(p.read_text("utf8")).get("id") == "EV-R1")
        data = json.loads(path.read_text("utf8"))
        data["inputs"]["specDigest"] = "0" * 64
        path.write_text(json.dumps(data), "utf8")
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertFalse(report["consistent"])
        self.assertIn("specDigest", self.mismatch_keys(report))

    def test_result_and_coverage_target_versions_match_raw_records(self):
        report = link_reconciliation.reconcile(self.build())
        assert_link_versions(self, report, raw_records(self.root))
        self.assertTrue({"result", "coverage"} <= {link["category"] for link in report["links"]})

    def test_evidenced_by_links_requirements_through_pattern(self):
        self.build()
        write_trace(self.root, "TR-EVID-VP-003-01", dict(id="VP-FIFO-003-01", fieldId="CP-01"), "evidenced_by", "EV-R1")
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertTrue(report["consistent"], report["problems"])
        self.assertEqual(link_triples(report), raw_links(raw_records(self.root)))
        via = [link for link in report["links"] if link["via"] == "TR-EVID-VP-003-01"]
        self.assertEqual({link["requirement"] for link in via}, verified_requirements(raw_records(self.root), "VP-FIFO-003-01"))
        self.assertEqual({link["category"] for link in via}, {"result"})

    def test_result_without_requirement_is_listed_as_unlinked(self):
        self.build()
        for t in self.raw("traces"):
            if t["relation"] == "verified_by" and t["to"]["id"] == "VP-FIFO-003-01":
                (self.root / ".sael/traces" / (t["id"] + ".json")).unlink()
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertEqual(report["unlinkedResults"], [dict(run="EV-R1", patternId="VP-FIFO-003-01", checkpointId="CP-01")])
        self.assertEqual(report["counts"]["result"], 0)

    def test_synthetic_run_inputs_are_listed_not_compared(self):
        self.build()
        path = next(p for p in (self.root / ".sael/evidence").glob("*.json") if json.loads(p.read_text("utf8")).get("id") == "EV-R1")
        data = json.loads(path.read_text("utf8"))
        data["provenance"] = "synthetic"
        data["inputs"]["specDigest"] = "0" * 64
        path.write_text(json.dumps(data), "utf8")
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertIn(dict(run="EV-R1", reason="synthetic"), report["unverifiedRuns"])
        self.assertNotIn("specDigest", {p["via"] for p in report["problems"] if p["code"] == "INPUT-MISMATCH"})

    def test_fresh_run_is_not_listed_as_unverified(self):
        report = link_reconciliation.reconcile(self.build())
        self.assertEqual(report["unverifiedRuns"], [])
        self.assertEqual(report["unlinkedResults"], [])


class DirectArtifactLinkTest(unittest.TestCase):
    """Requirement verified_by an SVA artifact and a checker artifact; expectations come from raw JSON."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = project_copy(tmp.name)

    def test_direct_sva_link_matches_raw_records(self):
        write_trace(self.root, "TR-DIRECT-SVA-001", dict(id="REQ-FIFO-001"), "verified_by", "ART-SVA", ["ANC-SVA-A-FULL-REJECT"])
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertTrue(report["consistent"], report["problems"])
        recs = raw_records(self.root)
        self.assertEqual(link_triples(report), raw_links(recs))
        self.assertIn("REQ-FIFO-001", report["reverseOf"]["ART-SVA|sva"])
        self.assertNotIn("ART-SVA|pattern", report["reverseOf"])
        link = next(link for link in report["links"] if link["via"] == "TR-DIRECT-SVA-001")
        self.assertEqual((link["category"], link["target"]), ("sva", "ART-SVA"))
        assert_link_versions(self, report, recs)

    def test_removed_direct_sva_link_is_reported_by_reverse_walk(self):
        write_trace(self.root, "TR-DIRECT-SVA-001", dict(id="REQ-FIFO-001"), "verified_by", "ART-SVA", ["ANC-SVA-A-FULL-REJECT"])
        model = model_loader.load(self.root)
        full = link_reconciliation._reverse_from_targets(model)
        self.assertIn(("REQ-FIFO-001", "sva", "ART-SVA"), full)
        with mock.patch.object(link_reconciliation, "_reverse_from_targets", return_value=full - {("REQ-FIFO-001", "sva", "ART-SVA")}):
            report = link_reconciliation.reconcile(model)
        self.assertFalse(report["consistent"])
        self.assertIn(dict(code="REVERSE-MISSING", requirement="REQ-FIFO-001", target="ART-SVA", via="sva"), report["problems"])

    def test_checker_observed_by_links_requirements_through_pattern(self):
        anchor = write_range_artifact(self.root, "ART-CHK", "checker", "verif/checker.sv", "assert property (p_chk);")
        write_trace(self.root, "TR-CHK-VP-003-01-CP-01", dict(id="VP-FIFO-003-01", fieldId="CP-01"), "observed_by", "ART-CHK", [anchor])
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertTrue(report["consistent"], report["problems"])
        recs = raw_records(self.root)
        self.assertEqual(link_triples(report), raw_links(recs))
        verifiers = verified_requirements(recs, "VP-FIFO-003-01")
        self.assertEqual(set(report["reverseOf"]["ART-CHK|checker"]), verifiers)
        self.assertIn("ART-CHK", {link["target"] for link in report["links"] if link["category"] == "checker"})
        assert_link_versions(self, report, recs)

    def test_checker_artifact_without_observed_by_is_not_linked(self):
        write_range_artifact(self.root, "ART-CHK", "checker", "verif/checker.sv", "assert property (p_chk);")
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertNotIn("ART-CHK|checker", report["reverseOf"])


class CoverageDefinitionLinkTest(unittest.TestCase):
    """Coverage definition artifact observed by a pattern expected checkpoint; expectations come from raw JSON."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = project_copy(tmp.name)
        line = "covergroup cg_fifo;"
        data = (line + "\n").encode()
        (self.root / "verif").mkdir(exist_ok=True)
        (self.root / "verif/coverage_def.txt").write_bytes(data)
        (self.root / ".sael/artifacts/ART-COV-DEF.json").write_text(json.dumps(dict(
            schemaVersion=1, kind="Artifact", id="ART-COV-DEF", title="ART-COV-DEF", revision=1, lifecycle="draft",
            owner="fixture", artifactKind="coverage", path="verif/coverage_def.txt",
            contentHash=hashlib.sha256(data).hexdigest(), profiles=["default"])), "utf8")
        (self.root / ".sael/anchors/ANC-COV-DEF.json").write_text(json.dumps(dict(
            schemaVersion=1, kind="Anchor", id="ANC-COV-DEF", title="ANC-COV-DEF", revision=1, lifecycle="draft",
            owner="fixture", artifact="ART-COV-DEF", anchorKind="range",
            locator=dict(type="range", textHash=hashlib.sha256(line.encode()).hexdigest()),
            snapshot=dict(contentHash=hashlib.sha256(data).hexdigest(),
                          span=dict(startLine=1, startColumn=1, endLine=1, endColumn=len(line) + 1)))), "utf8")
        self.write_trace("TR-COVDEF-VP-003-01-CP-01", dict(id="VP-FIFO-003-01", fieldId="CP-01"), "observed_by",
                         "ART-COV-DEF", ["ANC-COV-DEF"])

    def write_trace(self, tid, src, relation, dst, anchors=()):
        (self.root / ".sael/traces" / (tid + ".json")).write_text(json.dumps(dict(
            schemaVersion=1, kind="Trace", id=tid, title=tid, revision=1, lifecycle="draft", owner="fixture",
            **{"from": src}, relation=relation, to=dict(id=dst),
            anchors=[dict(anchorId=a, role="check", order=i) for i, a in enumerate(anchors)],
            role="verification", rationale="fixture", scope=["default"], origin="manual")), "utf8")

    def test_coverage_definition_links_match_raw_records(self):
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertTrue(report["consistent"], report["problems"])
        recs = raw_records(self.root)
        got = {(link["requirement"], link["category"], link["target"]) for link in report["links"]}
        self.assertEqual(got, raw_links(recs))
        verifiers = verified_requirements(recs, "VP-FIFO-003-01")
        self.assertGreater(len(verifiers), 1)
        self.assertEqual(report["counts"]["coverage"], len(verifiers))
        self.assertEqual(report["distinctTargets"]["coverage"], 1)
        self.assertEqual(set(report["reverseOf"]["ART-COV-DEF|coverage"]), verifiers)
        self.assertIn("ART-COV-DEF", report["manyToMany"]["targetsWithMultipleRequirements"])

    def test_coverage_definition_target_versions_match_raw_records(self):
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        assert_link_versions(self, report, raw_records(self.root))
        self.assertTrue(any(link["category"] == "coverage" and link["targetContentHash"] for link in report["links"]))

    def test_removed_observed_by_drops_coverage_definition_links(self):
        (self.root / ".sael/traces/TR-COVDEF-VP-003-01-CP-01.json").unlink()
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertEqual(report["counts"]["coverage"], 0)
        self.assertNotIn("ART-COV-DEF|coverage", report["reverseOf"])
        self.assertEqual(report["forward"], report["reverse"])

    def test_observed_by_from_requirement_is_rejected(self):
        self.write_trace("TR-COVDEF-REQ-A", dict(id="REQ-FIFO-003-A"), "observed_by", "ART-COV-DEF")
        report = link_reconciliation.reconcile(model_loader.load(self.root))
        self.assertFalse(report["consistent"])
        self.assertIn("MODEL-TRC-002", {p["code"] for p in report["problems"]})

    def test_missing_coverage_definition_in_reverse_walk_is_reported(self):
        model = model_loader.load(self.root)
        full = link_reconciliation._reverse_from_targets(model)
        missing = next(k for k in full if k[1] == "coverage" and k[2] == "ART-COV-DEF")
        with mock.patch.object(link_reconciliation, "_reverse_from_targets", return_value=full - {missing}):
            report = link_reconciliation.reconcile(model)
        self.assertFalse(report["consistent"])
        self.assertTrue(any(p["code"] == "REVERSE-MISSING" and p["requirement"] == missing[0]
                            and p["target"] == "ART-COV-DEF" for p in report["problems"]), report["problems"])


if __name__ == "__main__":
    unittest.main()
