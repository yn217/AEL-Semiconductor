"""REM-040: SARIF import status, SDC clock declarations and hierarchy clock/reset expressions through the real entry points."""
import hashlib
import json
import shutil
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import domain_model as dm
import evidence
import hierarchy
import model_loader
import sarif_adapter
import sdc_inspect
from project_init import record
from source_index import open_source


def sarif_status(invocations):
    run = {"tool": {"driver": {"name": "lint-tool", "version": "1"}},
           "results": [{"ruleId": "CDC-1", "message": {"text": "unsynchronised crossing"}}]}
    if invocations is not None:
        run["invocations"] = invocations
    with TemporaryDirectory() as tmp:
        root = Path(tmp) / "project"
        shutil.copytree(ROOT / "examples/sync_fifo", root)
        path = root / "verif/cdc.sarif"
        path.write_text(json.dumps({"version": "2.1.0", "runs": [run]}), "utf8")
        art = record("Artifact", "ART-SARIF", artifactKind="log", path="verif/cdc.sarif", profiles=["default"],
                     contentHash=hashlib.sha256(path.read_bytes()).hexdigest())
        (root / ".sael/artifacts/ART-SARIF.json").write_text(json.dumps(art), "utf8")
        model = model_loader.load(root)
        manifest = dict(schemaVersion=1, kind="EvidenceRun", id="EV-CDC", title="CDC", revision=1, lifecycle="draft",
                        owner="fixture", runId="cdc-1", profileId="default", tool=dict(name="lint-tool", version="1"),
                        seed=None, startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z",
                        provenance="imported", artifacts=["ART-SARIF"], results=[],
                        inputs=dict(evidence.input_digests(model), commandDigest="0" * 64))
        template = Path(tmp) / "run.json"
        template.write_text(json.dumps(manifest), "utf8")
        return sarif_adapter.normalize_with_status(model, template, "ART-SARIF", "cdc")[1]


class SarifImportStatus(unittest.TestCase):
    def test_import_does_not_imply_analysis_success(self):
        s = sarif_status(None)
        self.assertTrue(s["imported"])
        self.assertIsNone(s["analysisSucceeded"])
        self.assertEqual((s["diagnosticCount"], s["safetyClaim"]), (1, "none"))

    def test_tool_reported_success_and_failure_are_kept_apart(self):
        self.assertIs(sarif_status([{"executionSuccessful": True}])["analysisSucceeded"], True)
        failed = sarif_status([{"executionSuccessful": True}, {"executionSuccessful": False}])
        self.assertTrue(failed["imported"])
        self.assertIs(failed["analysisSucceeded"], False)

    def test_partial_or_malformed_invocation_is_not_success(self):
        self.assertIsNone(sarif_status([{"executionSuccessful": True}, {}])["analysisSucceeded"])
        self.assertIsNone(sarif_status([{"executionSuccessful": "true"}])["analysisSucceeded"])

    def test_invalid_category_is_rejected_before_any_status(self):
        with self.assertRaises(ValueError):
            sarif_adapter.normalize_with_status(None, "x", "A", "bogus")


class SdcDeclarations(unittest.TestCase):
    def declarations(self, text):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.sdc"
            path.write_text(text, encoding="utf8")
            return sdc_inspect.clock_declarations(sdc_inspect.inspect(open_source(path)), "ART-SDC")

    def test_clocks_and_async_groups_keep_their_source_line(self):
        clocks, rels = self.declarations(
            "create_clock -name wclk -period 10 [get_ports w]\ncreate_clock -name rclk -period 10 [get_ports r]\n"
            "set_clock_groups -asynchronous -group [get_clocks wclk] -group [get_clocks rclk]\n")
        self.assertEqual(set(clocks), {"wclk", "rclk"})
        self.assertEqual(clocks["rclk"]["anchorRef"], "ART-SDC:2")
        self.assertEqual([(r["a"], r["b"], r["anchorRef"]) for r in rels], [("wclk", "rclk", "ART-SDC:3")])
        self.assertEqual(dm.relation(clocks, rels, "wclk", "rclk")["relation"], "asynchronous")

    def test_same_period_alone_stays_unknown(self):
        clocks, rels = self.declarations(
            "create_clock -name a -period 10 [get_ports a]\ncreate_clock -name b -period 10 [get_ports b]\n")
        self.assertEqual(rels, [])
        self.assertEqual(dm.relation(clocks, rels, "a", "b")["relation"], "unknown")

    def test_groups_without_asynchronous_dynamic_and_unnamed_declare_nothing(self):
        clocks, rels = self.declarations(
            "set_clock_groups -physically_exclusive -group [get_clocks a] -group [get_clocks b]\n"
            "create_clock -period 5 [get_ports p]\ncreate_clock -name $n -period 5 [get_ports q]\n")
        self.assertEqual((clocks, rels), ({}, []))


class HierarchyDomains(unittest.TestCase):
    PAGE = dict(status="available", module="top", artifactId="ART-RTL", items=[
        dict(instance="u0", module="sub", connectionMode="named",
             connections=[dict(name="clk", expression="wclk"), dict(name="rst_n", expression="wrst_n"),
                          dict(name="d", expression="x")]),
        dict(instance="u1", module="sub", connectionMode="unsupported", connections=[])])

    def test_original_expressions_kept_for_declared_ports_only(self):
        a, b = hierarchy.instance_domains(self.PAGE, ["clk"], ["rst_n"])
        self.assertEqual(a["clocks"], [dict(port="clk", expression="wclk")])
        self.assertEqual(a["resets"], [dict(port="rst_n", expression="wrst_n")])
        self.assertEqual(a["anchorRef"], "ART-RTL#top/u0")
        self.assertEqual((b["status"], b["clocks"]), ("connections_unsupported", []))

    def test_nothing_guessed_without_declared_ports_or_page(self):
        self.assertEqual(hierarchy.instance_domains(self.PAGE, [])[0]["clocks"], [])
        self.assertEqual(hierarchy.instance_domains(dict(status="missing", items=[]), ["clk"]), [])


if __name__ == "__main__":
    unittest.main()
