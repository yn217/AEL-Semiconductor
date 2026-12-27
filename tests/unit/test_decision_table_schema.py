"""DecisionTable is a canonical record kind: schema v1 compatibility and loader checks."""
import copy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import model_loader

CASES = json.loads((ROOT / "tests/contracts/combination-schema-cases.json").read_text("utf-8"))["cases"]
TABLES = [c for c in CASES if c["record"].get("kind") == "DecisionTable"]
LEGACY_KINDS = {"Requirement", "Component", "Artifact", "Anchor", "VerificationObligation",
                "VerificationPattern", "Trace", "Review", "Waiver", "EvidenceRun"}


class Stub:
    """Minimal Model surface used by check_decision_table."""
    ref = model_loader.Model.ref
    check = model_loader.Model.check_decision_table

    def __init__(self, records):
        self.records = {r["id"]: r for r in records}
        self.profiles = {"default": {}}
        self.diagnostics = []

    def report(self, rule, entity, message, **_):
        self.diagnostics.append((rule, message))


def valid_table():
    return copy.deepcopy(next(c["record"] for c in TABLES if c["valid"]))


def anchors_of(table):
    found = set(table["sourceAnchorRefs"])
    for c in table["domainConstraints"]:
        found.update(c["sourceAnchorRefs"])
    for item in table["axes"] + table["outputs"]:
        found.update(item["sourceAnchorRefs"])
    for axis in table["axes"]:
        for p in axis["partitions"]:
            found.update(p["sourceAnchorRefs"])
    for rule in table["rules"]:
        found.update(rule["sourceAnchorRefs"] + rule["priorityAnchorRefs"])
    return found


def stub_for(table):
    records = [dict(id=table["componentRef"], kind="Component", lifecycle="draft", profiles=["default"])]
    records += [dict(id=domain, kind="DomainDefinition", lifecycle="draft", profileId="default",
                     clock=dict(componentRef=table["componentRef"]))
                for domain in {item["domainRef"] for item in table["axes"] + table["outputs"]}]
    records += [dict(id=a, kind="Anchor") for a in anchors_of(table)]
    return Stub(records)


class DecisionTableSchemaTest(unittest.TestCase):
    def test_formal_and_malformed_candidate_cases_match_loader_validation(self):
        self.assertTrue(any(c["valid"] for c in TABLES) and any(not c["valid"] for c in TABLES))
        for case in TABLES:
            with self.subTest(case["id"]):
                if case["valid"]:
                    model_loader.validate(case["record"])
                else:
                    with self.assertRaises(ValueError):
                        model_loader.validate(case["record"])

    def test_legacy_kinds_remain_registered_and_unknown_kinds_rejected(self):
        self.assertTrue(LEGACY_KINDS <= set(model_loader.validators()))
        self.assertIn("DecisionTable", model_loader.validators())
        for kind in ("OperationDefinition", "InteractionCase", "DomainDefinition", "ResourceDefinition"):
            self.assertIn(kind, model_loader.validators())
        for kind in ("Nonexistent",):
            with self.assertRaisesRegex(ValueError, "unknown record kind"):
                model_loader.validate(dict(kind=kind))

    def test_wrong_types_are_rejected(self):
        for mutate in (lambda t: t.update(revision="1"), lambda t: t.update(axes={}),
                       lambda t: t.update(extra=1), lambda t: t.pop("rules"),
                       lambda t: t.update(lifecycle="released")):
            table = valid_table()
            mutate(table)
            with self.subTest(str(mutate)), self.assertRaises(ValueError):
                model_loader.validate(table)

    def test_legacy_example_project_still_loads_without_schema_errors(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder) / "p"
            shutil.copytree(ROOT / "examples/sync_fifo", project)
            model = model_loader.load(project)
            self.assertFalse([d for d in model.diagnostics if d["ruleId"] == "SCH-001"])

    def test_loader_reports_schema_error_for_malformed_table_file(self):
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder) / "p"
            shutil.copytree(ROOT / "examples/sync_fifo", project)
            (project / ".sael").mkdir(exist_ok=True)
            bad = valid_table()
            bad["revision"] = "x"
            (project / ".sael" / "dt.json").write_text(json.dumps(bad), "utf-8")
            try:
                model = model_loader.load(project)
            except ValueError as exc:
                self.assertIn("revision", str(exc))
            else:
                self.assertTrue([d for d in model.diagnostics if d["ruleId"] == "SCH-001"])

    def test_real_loader_checks_table_domains_and_reads_legacy_records(self):
        table = valid_table()
        domain = copy.deepcopy(next(c["record"] for c in CASES
                                    if c["valid"] and c["record"]["kind"] == "DomainDefinition"))

        def use_fixture_refs(value):
            if isinstance(value, dict):
                for key, item in value.items():
                    if key == "componentRef":
                        value[key] = "CMP-FIFO"
                    elif key in ("sourceAnchorRefs", "priorityAnchorRefs"):
                        value[key] = ["ANC-SPEC-003-A"] if item else []
                    else:
                        use_fixture_refs(item)
            elif isinstance(value, list):
                for item in value:
                    use_fixture_refs(item)

        use_fixture_refs(table)
        use_fixture_refs(domain)
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder) / "p"
            shutil.copytree(ROOT / "examples/sync_fifo", project,
                            ignore=shutil.ignore_patterns(".sael-cache", ".sael-workbench"))
            table_path = project / ".sael/model/DT-FIFO.json"
            table_path.write_text(json.dumps(table), "utf8")
            (project / ".sael/model/CLK-FIFO.json").write_text(json.dumps(domain), "utf8")
            model = model_loader.load(project)
            self.assertIn("CMP-FIFO", model.records)
            self.assertIn(table["id"], model.records)
            self.assertFalse([d for d in model.diagnostics if d["entityId"] == table["id"]])
            table["outputs"][0]["domainRef"] = "CMP-FIFO"
            table_path.write_text(json.dumps(table), "utf8")
            model = model_loader.load(project)
            self.assertTrue(any(d["ruleId"] == "REF-001" and d["entityId"] == table["id"]
                                and "CMP-FIFO" in d["message"] for d in model.diagnostics))

    def test_loader_accepts_table_with_resolvable_references(self):
        table = valid_table()
        stub = stub_for(table)
        stub.check(table)
        self.assertEqual(stub.diagnostics, [])

    def test_component_profile_and_observable_component_are_checked(self):
        table = valid_table()
        stub = stub_for(table)
        stub.records[table["componentRef"]]["profiles"] = ["other"]
        table["outputs"][0]["observable"]["componentRef"] = "COMP-OTHER"
        stub.records["COMP-OTHER"] = dict(id="COMP-OTHER", kind="Component", lifecycle="deprecated", profiles=["default"])
        stub.check(table)
        self.assertEqual(sum(rule == "REF-001" for rule, _ in stub.diagnostics), 2)

    def test_component_changes_are_in_review_dependency_closure(self):
        table = valid_table()
        table["outputs"][0]["observable"]["componentRef"] = "COMP-OTHER"
        stub = stub_for(table)
        stub.records[table["id"]] = table
        deps = model_loader.Model.review_dependencies(stub, table["id"])
        self.assertIn(table["componentRef"], deps)
        self.assertIn("COMP-OTHER", deps)
        for item in table["axes"] + table["outputs"]:
            self.assertIn(item["domainRef"], deps)

    def test_domains_must_exist_with_matching_kind_and_profile(self):
        table = valid_table()
        domain_id = table["axes"][0]["domainRef"]
        for replacement in (None, dict(kind="Component", profiles=["default"]),
                            dict(kind="DomainDefinition", profileId="other"),
                            dict(kind="DomainDefinition", profileId="default", lifecycle="deprecated")):
            with self.subTest(replacement=replacement):
                stub = stub_for(table)
                if replacement is None:
                    stub.records.pop(domain_id)
                else:
                    stub.records[domain_id] = dict(id=domain_id, **replacement)
                stub.check(table)
                self.assertTrue(any(rule == "REF-001" and domain_id in msg for rule, msg in stub.diagnostics))

    def test_loader_reports_dangling_and_inconsistent_references(self):
        table = valid_table()
        cases = {
            "missing component": (lambda s, t: s.records.pop(t["componentRef"]), "REF-001"),
            "missing anchor": (lambda s, t: s.records.pop(sorted(anchors_of(t))[0]), "REF-001"),
            "unknown profile": (lambda s, t: s.profiles.clear(), "REF-001"),
            "duplicate axis": (lambda s, t: t["axes"].append(copy.deepcopy(t["axes"][0])), "ID-001"),
            "duplicate partition": (lambda s, t: t["axes"][0]["partitions"].append(
                copy.deepcopy(t["axes"][0]["partitions"][0])), "ID-001"),
            "selector unknown partition": (lambda s, t: t["rules"].append(
                dict(id="R-X", selector={t["axes"][0]["id"]: ["NOPE"]},
                     expectations={t["outputs"][0]["id"]: t["rules"][0]["expectations"][
                         t["outputs"][0]["id"]]} if t["rules"] else {},
                     priority=None, priorityAnchorRefs=[], sourceAnchorRefs=[])), "REF-001"),
            "expectation unknown output": (lambda s, t: t["rules"][0]["expectations"].update(
                {"NO-OUT": next(iter(t["rules"][0]["expectations"].values()))}), "REF-001"),
        }
        for name, (mutate, rule) in cases.items():
            t = copy.deepcopy(table)
            stub = stub_for(t)
            if name in {"selector unknown partition", "expectation unknown output"} and not t["rules"]:
                continue
            mutate(stub, t)
            with self.subTest(name):
                stub.diagnostics.clear()
                stub.check(t)
                self.assertIn(rule, [d[0] for d in stub.diagnostics])


if __name__ == "__main__":
    unittest.main()
