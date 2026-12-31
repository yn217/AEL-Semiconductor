import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import eda_capability
import eda_report as eda
import evidence
import model_loader
import sarif_adapter
from project_init import record


class EdaTests(unittest.TestCase):
    def test_sarif_diagnostics_and_location(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            shutil.copytree(ROOT / "examples/sync_fifo", root)
            report = {"version": "2.1.0", "runs": [{"tool": {"driver": {"name": "lint-tool", "version": "1"}},
                "results": [
                    {"ruleId": "L001", "level": "warning", "kind": "fail", "message": {"text": "Check reset"},
                     "locations": [{"physicalLocation": {"artifactLocation": {"uri": "rtl/sync_fifo.sv"},
                                                        "region": {"startLine": 26}}}]},
                    {"ruleId": "L002", "message": {"text": "Unmapped"},
                     "locations": [{"physicalLocation": {"artifactLocation": {"uri": "../outside.sv"},
                                                        "region": {"startLine": 1}}}]}]}]}
            path = root / "verif/lint.sarif"
            path.write_text(json.dumps(report), "utf8")
            artifact = record("Artifact", "ART-SARIF", artifactKind="log", path="verif/lint.sarif",
                profiles=["default"], contentHash=hashlib.sha256(path.read_bytes()).hexdigest())
            (root / ".sael/artifacts/ART-SARIF.json").write_text(json.dumps(artifact), "utf8")
            model = model_loader.load(root)
            run = dict(schemaVersion=1, kind="EvidenceRun", id="EV-LINT", title="Lint", revision=1,
                lifecycle="draft", owner="fixture", runId="lint-1", profileId="default",
                tool=dict(name="lint-tool", version="1"), seed=None, startedAt="2026-01-01T00:00:00Z",
                endedAt="2026-01-01T00:01:00Z", provenance="imported", artifacts=["ART-SARIF"], results=[],
                inputs=dict(evidence.input_digests(model), commandDigest="0"*64))
            template = Path(tmp) / "run.json"
            template.write_text(json.dumps(run), "utf8")
            normalized = sarif_adapter.normalize(model, template, "ART-SARIF", "lint")
            first, second = normalized["edaDiagnostics"]
            self.assertEqual(first["location"]["line"], 26)
            self.assertNotIn("location", second)
            self.assertEqual(second["unresolvedLocation"], "../outside.sv")
            template.write_text(json.dumps(normalized), "utf8")
            evidence.import_manifest(model, template, False)
            updated = model_loader.load(root)
            self.assertEqual(eda.diagnostic_page(updated, "lint")["total"], 2)

    def test_capability_classification(self):
        self.assertEqual(eda_capability.classify('tool', ' UNKNOWN ', 'sarif', '2.1.0')['status'], 'unsupported')
        self.assertEqual(eda_capability.classify('tool', '1', [], '1')['code'], 'EDA-152-E02')
        ok = eda_capability.classify("lint-tool", "1", "sarif", "2.1.0")
        self.assertEqual(ok["status"], "experimental")
        self.assertEqual(eda_capability.classify("lint-tool", "1", "sarif", "2.0.0")["code"], "EDA-152-E02")
        self.assertEqual(eda_capability.classify("lint-tool", "", "sarif", "2.1.0")["code"], "EDA-152-E01")
        self.assertEqual(eda_capability.classify("x", "unknown", "ael-eda-csv", "1")["status"], "unsupported")
        self.assertEqual(eda_capability.classify("x", "1", "vcd", "1")["status"], "unsupported")

    def test_units_and_context(self):
        c = dict(metric="power", operator="<=", value=5, unit="mW", scope="fifo", mode="idle",
                 corner="ss", domain="clk", conditionsDigest="0"*64)
        m = dict(c, value=.004, unit="W")
        self.assertEqual(eda.compare(c, m)["margin"], "1")
        self.assertEqual(eda.compare(c, dict(m, mode="active"))["status"], "incomparable")
        self.assertEqual(eda.compare(c, dict(m, unit="cycles"))["status"], "incomparable")
        self.assertEqual(eda.compare(c, dict(m, value=.006))["status"], "fail")

    def test_frequency_units_convert_and_cycles_never_match_time(self):
        c = dict(metric="frequency", operator=">=", value=800, unit="MHz", scope="fifo", mode="active",
                 corner="ss", domain="clk", conditionsDigest="0"*64)
        hz = eda.compare(c, dict(c, value="800000000", unit="Hz"))
        self.assertEqual((hz["status"], Decimal(hz["margin"])), ("pass", 0))
        self.assertEqual(eda.compare(c, dict(c, value="750000000", unit="Hz"))["status"], "fail")
        ghz = eda.compare(dict(c, unit="Hz", value="800000000"), dict(c, value="0.8", unit="GHz"))
        self.assertEqual((ghz["status"], Decimal(ghz["margin"])), ("pass", 0))
        latency = dict(c, metric="latency", operator="<=", value=10, unit="cycles")
        self.assertEqual(eda.compare(latency, dict(latency, value=5, unit="ns")),
                         dict(status="incomparable", reasons=["unit"]))

    def test_stage_and_power_state_context(self):
        c = dict(metric="power", operator="<=", value=5, unit="mW", scope="fifo", mode="idle",
                 corner="ss", domain="clk", conditionsDigest="0"*64, stage="post_route", powerState="on")
        m = dict(c, value=4)
        self.assertEqual(eda.compare(c, m)["status"], "pass")
        self.assertEqual(eda.compare(c, dict(m, stage="pre_cts"))["reasons"], ["stage"])
        self.assertEqual(eda.compare(c, dict(m, powerState="retention"))["status"], "incomparable")
        missing = {k: v for k, v in m.items() if k != "powerState"}
        self.assertEqual(eda.compare(c, missing), dict(status="unknown", reasons=["powerState"]))
        legacy = {k: v for k, v in c.items() if k not in ("stage", "powerState")}
        self.assertEqual(eda.compare(legacy, dict(m, stage="pre_cts"))["status"], "unknown")
        self.assertEqual(eda.compare(legacy, {k: v for k, v in legacy.items() if k != "operator"})["status"], "pass")

    def test_missing_context_never_passes(self):
        c = dict(metric="frequency", operator=">=", value=800, unit="MHz", scope="fifo", mode="active",
                 corner="ss", domain="clk", conditionsDigest="0"*64)
        self.assertEqual(eda.compare(c, dict(c, value=750))["status"], "fail")
        self.assertEqual(eda.compare(c, dict(c, corner="ff"))["status"], "incomparable")
        self.assertEqual(eda.compare(dict(c, domain=""), dict(c, domain="")),
                         dict(status="unknown", reasons=["domain"]))
        with self.assertRaises(ValueError):
            eda.compare(dict(c, operator="<"), c)

    def test_corner_and_domain_mismatch_stop_comparison(self):
        c = dict(metric="power", operator="<=", value=5, unit="mW", scope="fifo", mode="idle",
                 corner="ss", domain="clk", conditionsDigest="0"*64)
        m = dict(c, value=4)
        self.assertEqual(eda.compare(c, m)["status"], "pass")
        self.assertEqual(eda.compare(c, dict(m, corner="ff")), dict(status="incomparable", reasons=["corner"]))
        self.assertEqual(eda.compare(c, dict(m, domain="clk2")), dict(status="incomparable", reasons=["domain"]))
        both = eda.compare(c, dict(m, corner="ff", domain="clk2", mode="active"))
        self.assertEqual(both["status"], "incomparable")
        self.assertEqual(both["reasons"], ["mode", "corner", "domain"])

    def test_multiple_corners_judged_individually_and_missing_corner_not_pass(self):
        def constraint(corner):
            return dict(id="LIMIT-" + corner, metric="power", operator="<=", value=5, unit="mW", scope="fifo",
                        mode="idle", corner=corner, domain="clk", conditionsDigest="0"*64, profiles=["default"])

        def measurement(corner, value):
            return dict(requirementId="REQ-1", metric="power", value=value, unit="mW", scope="fifo", mode="idle",
                        corner=corner, domain="clk", conditionsDigest="0"*64, method="measured")

        run = dict(id="EV-1", runId="r1", tool=dict(name="fixture", version="1"))
        req = dict(id="REQ-1", kind="Requirement",
                   edaConstraints=[constraint("ss"), constraint("ff"), constraint("tt")])

        class Model:
            profile = "default"
            records = {"REQ-1": req}
            by_kind = {"Requirement": [req]}
            runs = {"EV-1": "current"}
            eda_measurement_index = {("REQ-1", "power"): [(run, measurement("ss", 4)), (run, measurement("ff", 6))]}

        pairs = {(r["constraint"]["corner"], r["measurement"]["corner"]): r["status"] for r in eda.rows(Model)}
        self.assertEqual(pairs[("ss", "ss")], "informational")
        self.assertEqual(pairs[("ff", "ff")], "informational")
        self.assertEqual({r["comparison"]["status"] for r in eda.rows(Model)
                          if r["status"] == "informational"}, {"pass", "fail"})
        self.assertEqual(pairs[("ss", "ff")], "incomparable")
        self.assertEqual(pairs[("ff", "ss")], "incomparable")
        self.assertEqual({s for (c, m), s in pairs.items() if c == "tt"}, {"incomparable"})

    def test_per_corner_constraints_with_matching_measurements(self):
        def constraint(corner):
            return dict(id="LIMIT-" + corner, metric="power", operator="<=", value=5, unit="mW", scope="fifo",
                        mode="idle", corner=corner, domain="clk", conditionsDigest="0"*64, profiles=["default"])

        def measurement(corner, value):
            return dict(requirementId="REQ-1", metric="power", value=value, unit="mW", scope="fifo", mode="idle",
                        corner=corner, domain="clk", conditionsDigest="0"*64, method="measured")

        # Each constraint is compared with every measurement of the metric; only same-corner pairs are comparable.
        ss, ff = constraint("ss"), constraint("ff")
        self.assertEqual(eda.compare(ss, measurement("ss", 4))["status"], "pass")
        self.assertEqual(eda.compare(ff, measurement("ff", 6))["status"], "fail")
        self.assertEqual(eda.compare(ff, measurement("ss", 4))["status"], "incomparable")

        run = dict(id="EV-1", runId="r1", tool=dict(name="fixture", version="1"))
        req = dict(id="REQ-1", kind="Requirement", edaConstraints=[ss, ff, constraint("tt")])

        class Model:
            profile = "default"
            records = {"REQ-1": req}
            by_kind = {"Requirement": [req]}
            runs = {"EV-1": "current"}
            eda_measurement_index = {("REQ-1", "power"): [(run, measurement("ss", 4))]}

        out = list(eda.rows(Model))
        by_pair = {(r["constraint"]["corner"], r["measurement"]["corner"]): r["status"] for r in out}
        self.assertEqual(by_pair[("ss", "ss")], "informational")
        self.assertEqual(by_pair[("ff", "ss")], "incomparable")
        self.assertEqual(by_pair[("tt", "ss")], "incomparable")
        self.assertNotIn("pass", [s for (c, mc), s in by_pair.items() if c != mc])

    def test_csv_to_evidence(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            shutil.copytree(ROOT / "examples/sync_fifo", root)
            reqpath = root / ".sael/requirements/REQ-FIFO-003-A.json"
            req = json.loads(reqpath.read_text("utf8"))
            constraint = dict(id="LIMIT-01", metric="power", operator="<=", value=5, unit="mW",
                scope="fifo", mode="idle", corner="ss", domain="clk", conditionsDigest="0"*64, profiles=["default"])
            reqpath.write_text(json.dumps(dict(req, edaConstraints=[constraint])), "utf8")
            path = root / "verif/power.csv"
            with path.open("w", encoding="utf8", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=eda.CSV_FIELDS)
                writer.writeheader()
                writer.writerow(dict(id="MEAS-01", requirementId=req["id"], metric="power", value="0.004",
                    unit="W", scope="fifo", mode="idle", corner="ss", domain="clk",
                    conditionsDigest="0"*64, method="measured"))
            artifact = record("Artifact", "ART-POWER", artifactKind="log", path="verif/power.csv",
                profiles=["default"], contentHash=hashlib.sha256(path.read_bytes()).hexdigest())
            (root / ".sael/artifacts/ART-POWER.json").write_text(json.dumps(artifact), "utf8")
            model = model_loader.load(root)
            run = dict(schemaVersion=1, kind="EvidenceRun", id="EV-POWER", title="Power", revision=1,
                lifecycle="draft", owner="fixture", runId="power-1", profileId="default",
                tool=dict(name="fixture", version="1"), seed=None, startedAt="2026-01-01T00:00:00Z",
                endedAt="2026-01-01T00:01:00Z", provenance="imported", artifacts=["ART-POWER"], results=[],
                inputs=dict(evidence.input_digests(model), commandDigest="0"*64))
            template = Path(tmp) / "template.json"
            template.write_text(json.dumps(run), "utf8")
            normalized = eda.normalize(model, template, "ART-POWER")
            self.assertEqual(normalized["edaMeasurements"][0]["sourceLine"], 2)
            template.write_text(json.dumps(normalized), "utf8")
            evidence.import_manifest(model, template, False)
            updated = model_loader.load(root)
            row = eda.page(updated, req["id"])["items"][0]
            self.assertEqual(row["status"], "informational")
            self.assertEqual(row["comparison"]["status"], "pass")
            self.assertEqual(row["comparison"]["margin"], "1")
            self.assertFalse(row["provenance"]["evidenceAccepted"])

    def test_synthetic_eda_measurement_is_never_a_formal_result(self):
        fx = ImportFixture(self, "p.csv", csv_text([GOOD_ROW]))
        req_path = fx.root / ".sael/requirements/REQ-FIFO-003-A.json"
        req = json.loads(req_path.read_text("utf8"))
        constraint = dict(id="LIMIT-01", metric="power", operator="<=", value=5, unit="mW", scope="fifo",
                          mode="idle", corner="ss", domain="clk", conditionsDigest="0"*64, profiles=["default"])
        req_path.write_text(json.dumps(dict(req, edaConstraints=[constraint])), "utf8")
        model = model_loader.load(fx.root)
        template = json.loads(fx.template.read_text("utf8"))
        fx.template.write_text(json.dumps(dict(template, provenance="synthetic")), "utf8")
        normalized = eda.normalize(model, fx.template, "ART-IN")
        fx.template.write_text(json.dumps(normalized), "utf8")
        evidence.import_manifest(model, fx.template, False)
        updated = model_loader.load(fx.root)
        self.assertEqual(updated.runs["EV-IN"], "demo")
        row = eda.page(updated, req["id"])["items"][0]
        self.assertEqual((row["status"], row["reason"], row["runState"]), ("informational", "demo", "demo"))
        self.assertNotIn("margin", row)

    def test_sarif_report_pointer_resolves_to_source_result(self):
        text = json.dumps({"version": "2.1.0", "runs": [{"tool": {"driver": {"name": "lint-tool", "version": "1"}},
            "results": [{"ruleId": "A", "message": {"text": "first"}},
                        {"ruleId": "B", "message": {"text": "second"}}]}]})
        fx = ImportFixture(self, "l.sarif", text, tool=("lint-tool", "1"))
        items = sarif_adapter.normalize(fx.model, fx.template, "ART-IN", "lint")["edaDiagnostics"]
        self.assertEqual(len(items), 2)
        for item in items:
            self.assertEqual((item["artifactId"], item["contentHash"]),
                             ("ART-IN", hashlib.sha256(text.encode("utf8")).hexdigest()))
            node = json.loads(text)
            for part in item["reportPointer"].split("/")[1:]:
                node = node[int(part)] if isinstance(node, list) else node[part]
            self.assertEqual((node["ruleId"], node["message"]["text"]),
                             (item["ruleId"], item["message"]))


CONSTRAINT = dict(id="LIMIT-01", metric="power", operator="<=", value=5, unit="mW", scope="fifo", mode="idle",
                  corner="ss", domain="clk", conditionsDigest="0"*64, profiles=["default"])


def measurement(**over):
    return dict(dict(requirementId="REQ-1", metric="power", value=4, unit="mW", scope="fifo", mode="idle",
                     corner="ss", domain="clk", conditionsDigest="0"*64, method="measured",
                     artifactId="ART-X", contentHash="a"*64, sourceLine=7), **over)


def fake_model(meas, tool, state="current"):
    run = dict(id="EV-1", runId="r1", tool=tool)
    req = dict(id="REQ-1", kind="Requirement", edaConstraints=[CONSTRAINT])

    class Model:
        profile = "default"
        records = {"REQ-1": req}
        by_kind = {"Requirement": [req]}
        runs = {"EV-1": state}
        eda_measurement_index = {("REQ-1", "power"): [(run, m) for m in meas]}

    return Model


class IngestPathTests(unittest.TestCase):
    def test_supported_tool_keeps_provenance(self):
        row = list(eda.rows(fake_model([measurement()], dict(name="fixture", version="1"))))[0]
        self.assertEqual(row["status"], "informational")
        self.assertEqual(row["comparison"]["status"], "pass")
        self.assertEqual(row["provenance"], dict(tool=dict(name="fixture", version="1"), artifactId="ART-X",
                                                 contentHash="a"*64, sourceLine=7, capability="experimental",
                                                 formatId="ael-eda-csv", formatVersion="1", evidenceAccepted=False))

    def test_unsupported_tool_version_is_informational(self):
        for tool in (dict(name="fixture", version="unknown"), dict(name="fixture", version=""),
                     dict(name="unknown", version="1")):
            row = list(eda.rows(fake_model([measurement()], tool)))[0]
            self.assertEqual(row["status"], "informational")
            self.assertEqual(row["reason"], "EDA-152-E01")
            self.assertEqual(row["comparison"]["status"], "pass")
            self.assertEqual(row["provenance"]["capability"], "unsupported")
            self.assertEqual(row["provenance"]["sourceLine"], 7)

    def test_non_measured_or_stale_run_is_informational(self):
        row = list(eda.rows(fake_model([measurement(method="model")], dict(name="f", version="1"))))[0]
        self.assertEqual((row["status"], row["reason"]), ("informational", "model"))
        row = list(eda.rows(fake_model([measurement()], dict(name="f", version="1"), state="stale")))[0]
        self.assertEqual((row["status"], row["reason"]), ("informational", "stale"))

    def test_different_conditions_incomparable_via_rows_and_page(self):
        tool = dict(name="fixture", version="1")
        variants = [dict(corner="ff"), dict(domain="clk2"), dict(mode="active"), dict(scope="top"),
                    dict(conditionsDigest="1"*64), dict(unit="cycles")]
        model = fake_model([measurement(**v) for v in variants], tool)
        for source in (list(eda.rows(model)), eda.page(model, "REQ-1")["items"]):
            self.assertEqual(len(source), len(variants))
            for row in source:
                self.assertEqual(row["status"], "incomparable")
                self.assertNotIn("margin", row)
                self.assertEqual(row["provenance"]["artifactId"], "ART-X")

    def test_missing_measurement(self):
        model = fake_model([], dict(name="f", version="1"))
        self.assertEqual([r["status"] for r in eda.rows(model)], ["missing"])


class ImportFixture:
    def __init__(self, testcase, name, data, tool=("fixture", "1")):
        tmp = TemporaryDirectory()
        testcase.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "project"
        shutil.copytree(ROOT / "examples/sync_fifo", self.root)
        path = self.root / "verif" / name
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf8"))
        artifact = record("Artifact", "ART-IN", artifactKind="log", path="verif/" + name, profiles=["default"],
                          contentHash=hashlib.sha256(path.read_bytes()).hexdigest())
        (self.root / ".sael/artifacts/ART-IN.json").write_text(json.dumps(artifact), "utf8")
        self.model = model_loader.load(self.root)
        run = dict(schemaVersion=1, kind="EvidenceRun", id="EV-IN", title="In", revision=1, lifecycle="draft",
                   owner="fixture", runId="in-1", profileId="default", tool=dict(name=tool[0], version=tool[1]),
                   seed=None, startedAt="2026-01-01T00:00:00Z", endedAt="2026-01-01T00:01:00Z",
                   provenance="imported", artifacts=["ART-IN"], results=[],
                   inputs=dict(evidence.input_digests(self.model), commandDigest="0"*64))
        self.template = Path(tmp.name) / "t.json"
        self.template.write_text(json.dumps(run), "utf8")


def csv_text(rows, header=eda.CSV_FIELDS):
    out = [",".join(header)]
    for r in rows:
        out.append(",".join(r))
    return "\r\n".join(out) + "\r\n"


GOOD_ROW = ["M1", "REQ-FIFO-003-A", "power", "0.004", "W", "fifo", "idle", "ss", "clk", "0"*64, "measured"]


class CsvRejectionTests(unittest.TestCase):
    def normalize(self, data):
        fx = ImportFixture(self, "p.csv", data)
        return eda.normalize(fx.model, fx.template, "ART-IN")

    def test_good_csv_control(self):
        out = self.normalize(csv_text([GOOD_ROW]))
        self.assertEqual(out["edaMeasurements"][0]["sourceLine"], 2)
        self.assertEqual(out["edaMeasurements"][0]["artifactId"], "ART-IN")

    def test_csv_preserves_stage_and_power_state(self):
        out = self.normalize(csv_text([GOOD_ROW + ["post_route", "on"]],
                                      (*eda.CSV_FIELDS, *eda.OPTIONAL_CONTEXT)))
        row = out["edaMeasurements"][0]
        self.assertEqual((row["stage"], row["powerState"]), ("post_route", "on"))

    def test_column_mismatch_rejected(self):
        swapped = list(eda.CSV_FIELDS)
        swapped[0], swapped[1] = swapped[1], swapped[0]
        for header in (swapped, list(eda.CSV_FIELDS[:-1]), list(eda.CSV_FIELDS) + ["extra"]):
            with self.assertRaisesRegex(ValueError, "Expected CSV columns"):
                self.normalize(csv_text([], header))

    def test_short_and_long_rows_rejected(self):
        for row in (GOOD_ROW[:-1], GOOD_ROW + ["extra"]):
            with self.assertRaisesRegex(ValueError, "Invalid or oversized"):
                self.normalize(csv_text([row]))

    def test_multiline_and_blank_rows_rejected(self):
        multiline = GOOD_ROW[:]
        multiline[0] = '"M\n1"'
        with self.assertRaisesRegex(ValueError, "Multiline or blank"):
            self.normalize(csv_text([multiline]))
        text = csv_text([GOOD_ROW]) + "\r\n" + ",".join(GOOD_ROW[:0] + ["M2"] + GOOD_ROW[1:]) + "\r\n"
        with self.assertRaisesRegex(ValueError, "Multiline or blank"):
            self.normalize(text)

    def test_more_than_10000_rows_rejected(self):
        line = ",".join(GOOD_ROW)
        header = ",".join(eda.CSV_FIELDS)
        with self.assertRaisesRegex(ValueError, "oversized"):
            self.normalize(header + "\n" + "\n".join([line] * 10001) + "\n")

    def test_bad_values_rejected(self):
        for value in ("abc", "nan", "1e500"):
            row = GOOD_ROW[:]
            row[3] = value
            with self.assertRaises(ValueError):
                self.normalize(csv_text([row]))

    def test_unsupported_tool_version_csv_imports_but_stays_informational(self):
        fx = ImportFixture(self, "p.csv", csv_text([GOOD_ROW]), tool=("fixture", "unknown"))
        out = eda.normalize(fx.model, fx.template, "ART-IN")
        self.assertEqual(out["tool"]["version"], "unknown")
        self.assertEqual(eda_capability.classify("fixture", "unknown", "ael-eda-csv", "1")["code"], "EDA-152-E01")


class SarifRejectionTests(unittest.TestCase):
    def report(self, **over):
        base = {"version": "2.1.0", "runs": [{"tool": {"driver": {"name": "lint-tool", "version": "1"}},
                                              "results": [{"ruleId": "L1", "message": {"text": "m"}}]}]}
        return json.dumps(dict(base, **over))

    def normalize(self, text, tool=("lint-tool", "1")):
        fx = ImportFixture(self, "l.sarif", text, tool=tool)
        return sarif_adapter.normalize(fx.model, fx.template, "ART-IN", "lint")

    def test_good_control(self):
        self.assertEqual(len(self.normalize(self.report())["edaDiagnostics"]), 1)

    def test_unknown_tool_version_rejected_with_e01(self):
        text = self.report(runs=[{"tool": {"driver": {"name": "lint-tool", "version": "unknown"}},
                                  "results": []}])
        with self.assertRaisesRegex(ValueError, "EDA-152-E01"):
            self.normalize(text, tool=("lint-tool", "unknown"))

    def test_non_2_1_0_version_rejected(self):
        for version in ("2.0.0", "2.1", "3.0.0"):
            with self.assertRaisesRegex(ValueError, "SARIF 2.1.0"):
                self.normalize(self.report(version=version))

    def test_tool_mismatch_and_multiple_runs_rejected(self):
        with self.assertRaisesRegex(ValueError, "differs from the run template"):
            self.normalize(self.report(), tool=("lint-tool", "2"))
        run = json.loads(self.report())["runs"][0]
        with self.assertRaisesRegex(ValueError, "SARIF 2.1.0"):
            self.normalize(self.report(runs=[run, run]))


if __name__ == "__main__":
    unittest.main()
