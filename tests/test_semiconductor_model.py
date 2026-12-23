"""Focused schema, profile resolution and expression tests for semiconductor types."""
import json
from hashlib import sha256
import shutil
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import model_loader
from semiconductor_model import evaluate_width


class SemiconductorModelTest(unittest.TestCase):
    def test_concurrent_profile_catalog_build_is_shared_and_failure_retries(self):
        model = model_loader.Model.__new__(model_loader.Model)
        model._sv_unit_lock = threading.Lock()
        model._profile_module_sources, model._profile_module_builds = {}, {}
        entered, release = threading.Event(), threading.Event()
        result = ({"top": ("ART-RTL",)}, None)

        def build(profile):
            entered.set()
            self.assertTrue(release.wait(3))
            return result

        with patch.object(model, "_build_profile_module_sources", side_effect=build) as scan, ThreadPoolExecutor(4) as pool:
            first = pool.submit(model.profile_module_sources, "default")
            try:
                self.assertTrue(entered.wait(3))
                others = [pool.submit(model.profile_module_sources, "default") for _ in range(3)]
            finally:
                release.set()
            self.assertTrue(all(f.result(timeout=3) is result for f in [first, *others]))
            self.assertEqual(scan.call_count, 1)
        with patch.object(model, "_build_profile_module_sources", side_effect=[OSError("failed"), result]):
            with self.assertRaises(OSError):
                model.profile_module_sources("other")
            self.assertIs(model.profile_module_sources("other"), result)

    def test_hdl_path_catalog_is_reused_across_profiles(self):
        class Records(dict):
            scans = 0

            def items(self):
                self.scans += 1
                return super().items()

        model = model_loader.Model.__new__(model_loader.Model)
        model._sv_unit_lock = threading.Lock()
        model._profile_module_sources = {}
        model._profile_module_builds = {}
        model.records = Records({"A": {"kind": "Artifact", "artifactKind": "rtl", "path": "rtl/a.sv"}})
        model.profiles = {"one": {"orderedSources": []}, "two": {"orderedSources": []}}
        model.sources = {}
        self.assertEqual(model.profile_module_sources("one"), ({}, None))
        self.assertEqual(model.profile_module_sources("two"), ({}, None))
        self.assertEqual(model.records.scans, 1)
        self.assertEqual(model._hdl_paths, {"rtl/a.sv": ("A",)})

    def test_profile_catalog_reuses_outline_unit_scan(self):
        from source_index import open_source
        from sv_adapter import module_units
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "a.sv"
            path.write_text("module a; endmodule\nmodule b; endmodule\n", encoding="utf8")
            model = model_loader.Model.__new__(model_loader.Model)
            model._profile_module_sources, model.sv_module_names = {}, {}
            model._profile_module_builds = {}
            model.sv_unit_ranges, model._sv_unit_builds = {}, {}
            model.sv_unit_lookup = {}
            model._sv_unit_lock = threading.Lock()
            model.sources = {"ART-A": open_source(path)}
            model.records = {"ART-A": {"kind": "Artifact", "artifactKind": "rtl", "path": "a.sv"}}
            model.profiles = {"default": {"orderedSources": ["a.sv"]}}
            with patch("sv_adapter.module_units", wraps=module_units) as scan:
                model.sv_units("ART-A")
                self.assertEqual(model.profile_module_sources("default"),
                                 ({"a": ("ART-A",), "b": ("ART-A",)}, None))
                ranges = model.sv_navigation_units("ART-A")
                self.assertIs(model.sv_navigation_units("ART-A"), ranges)
                self.assertEqual(len(ranges), 2)
                self.assertEqual(scan.call_count, 1)

    def test_profile_module_catalog_is_shared_and_rejects_ambiguous_paths(self):
        model = model_loader.Model.__new__(model_loader.Model)
        model._sv_unit_lock = threading.Lock()
        model._profile_module_sources = {}
        model._profile_module_builds = {}
        model.sv_module_names = {}
        model.profiles = {"default": {"orderedSources": ["rtl/a.sv", "rtl/b.sv"]}}
        model.records = {
            "ART-A": {"kind": "Artifact", "artifactKind": "rtl", "path": "rtl/a.sv"},
            "ART-B": {"kind": "Artifact", "artifactKind": "rtl", "path": "rtl/b.sv"},
        }
        model.sources = {"ART-A": object(), "ART-B": object()}
        with patch.object(model, "sv_units", side_effect=[{"a": [()], "dup": [(), ()]}, {"b": [()]}]) as scan:
            first = model.profile_module_sources("default")
            for _ in range(100):
                self.assertIs(model.profile_module_sources("default"), first)
            self.assertEqual(scan.call_count, 2)
        self.assertEqual(first, ({"a": ("ART-A",), "dup": ("ART-A", "ART-A"), "b": ("ART-B",)}, None))
        model._profile_module_sources.clear()
        model.records["ART-C"] = dict(model.records["ART-A"])
        model._hdl_paths = None  # Simulate a new immutable snapshot.
        self.assertIn("ambiguous", model.profile_module_sources("default")[1])

    def test_semiconductor_parameter_schema_branches(self):
        schema = json.loads((ROOT / "contracts/schemas/record.schema.json").read_text("utf8"))
        validator = Draft202012Validator(schema)
        base = self.component()
        extension = base["extensions"]["semiconductor"]
        extension["parameters"] = [{"id": "MODE", "type": "Enum", "default": "A"}]
        self.assertTrue(list(validator.iter_errors(base)))
        extension["parameters"][0]["values"] = ["A", "B"]
        self.assertFalse(list(validator.iter_errors(base)))
        extension["parameters"] = [{"id": "COUNT", "type": "UInt", "default": 1, "values": ["x"]}]
        self.assertTrue(list(validator.iter_errors(base)))
        extension["parameters"] = []
        extension.pop("rtlModule")
        self.assertTrue(list(validator.iter_errors(base)))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = shutil.copytree(ROOT / "examples/sync_fifo", Path(temp.name) / "fifo")
        self.component_path = self.project / ".sael/model/CMP-FIFO.json"
        self.project_path = self.project / "sael.project.yaml"

    def component(self):
        return model_loader.read_object(self.component_path)

    def write_component(self, value):
        self.component_path.write_text(json.dumps(value), encoding="utf8")

    def profile(self):
        return model_loader.read_object(self.project_path)["profiles"][0]

    def test_width_expression_subset(self):
        self.assertEqual(evaluate_width("max(1, clog2(DEPTH))", {"DEPTH": 8}), 3)
        self.assertEqual(evaluate_width("ceil_div(WIDTH, 8)", {"WIDTH": 33}), 5)
        self.assertEqual(evaluate_width("-7 / 3 * -1", {}), 2)
        for expression in ("clog2(0)", "1 / 0", "WIDTH.__class__", "__import__('os')"):
            with self.assertRaises(ValueError, msg=expression):
                evaluate_width(expression, {"WIDTH": 8})

    def test_profile_override_resolves_component_bits(self):
        config = model_loader.read_object(self.project_path)
        config["profiles"][0]["parameterOverrides"] = {"WIDTH": "64", "DEPTH": "16"}
        self.project_path.write_text(json.dumps(config), encoding="utf8")
        model = model_loader.load(self.project)
        compiled = model.typed_components["CMP-FIFO"]
        self.assertEqual(compiled["parameters"], {"WIDTH": 64, "DEPTH": 16})
        self.assertEqual(compiled["portWidths"]["wr_data"], 64)
        self.assertEqual(compiled["portWidths"]["rd_data"], 64)
        self.assertEqual(compiled["clockDomains"]["CLK-FIFO"]["frequencyHz"], "100000000")
        self.assertEqual(compiled["rtlCheck"]["status"], "matched")
        self.assertEqual(compiled["rtlCheck"]["ports"]["wr_data"]["rtlWidth"], 64)
        self.assertFalse(any(d["ruleId"].startswith("LNG-") for d in model.diagnostics))

    def test_rtl_port_width_mismatch_blocks_check(self):
        component = self.component()
        component["extensions"]["semiconductor"]["ports"][3]["dataType"]["widthExpr"] = "WIDTH + 1"
        self.write_component(component)
        model = model_loader.load(self.project)
        compiled = model.typed_components["CMP-FIFO"]
        self.assertEqual(compiled["rtlCheck"]["status"], "mismatch")
        self.assertEqual(compiled["rtlCheck"]["ports"]["wr_data"]["rtlWidth"], 32)
        self.assertIn("LNG-002", {d["ruleId"] for d in model.diagnostics})

    def test_explicit_top_instance_path_checks_named_bindings_and_parameters(self):
        top = self.project / "rtl/fifo_top.sv"
        source = """module fifo_system #(parameter int WIDTH=32, parameter int DEPTH=8) (
  input logic clk, rst_n, wr_en, rd_en,
  input logic [WIDTH-1:0] wr_data,
  output logic full, empty, wr_accept, rd_accept, rd_valid,
  output logic [WIDTH-1:0] rd_data
);
  sync_fifo #(.WIDTH(WIDTH), .DEPTH(DEPTH)) u_fifo (
    .clk(clk), .rst_n(rst_n), .wr_en(wr_en), .wr_data(wr_data), .rd_en(rd_en),
    .full(full), .empty(empty), .wr_accept(wr_accept), .rd_accept(rd_accept),
    .rd_valid(rd_valid), .rd_data(rd_data)
  );
endmodule
"""
        top.write_text(source, encoding="utf8")
        raw = top.read_bytes()
        artifact = {"schemaVersion": 1, "id": "ART-FIFO-TOP", "title": "rtl/fifo_top.sv",
                    "revision": 1, "lifecycle": "draft", "owner": "fixture", "kind": "Artifact",
                    "artifactKind": "rtl", "path": "rtl/fifo_top.sv",
                    "contentHash": sha256(raw).hexdigest(), "profiles": ["default"]}
        (self.project / ".sael/artifacts/ART-FIFO-TOP.json").write_text(
            json.dumps(artifact), encoding="utf8")
        config = model_loader.read_object(self.project_path)
        config["profiles"][0]["topModules"] = ["fifo_system"]
        config["profiles"][0]["orderedSources"] = [
            "rtl/fifo_top.sv", "rtl/sync_fifo.sv", "verif/fifo_sva.sv"]
        self.project_path.write_text(json.dumps(config), encoding="utf8")
        component = self.component()
        extension = component["extensions"]["semiconductor"]
        extension["rtlTopModule"] = "fifo_system"
        extension["rtlInstancePath"] = ["u_fifo"]
        self.write_component(component)

        model = model_loader.load(self.project)
        check = model.typed_components["CMP-FIFO"]["instanceCheck"]
        self.assertEqual(check["status"], "matched")
        self.assertEqual(check["ports"]["wr_data"]["expression"], "wr_data")
        self.assertFalse(any(d["ruleId"].startswith("LNG-") for d in model.diagnostics))

        top.write_text(source.replace(", .rd_data(rd_data)", ""), encoding="utf8")
        artifact["contentHash"] = sha256(top.read_bytes()).hexdigest()
        (self.project / ".sael/artifacts/ART-FIFO-TOP.json").write_text(
            json.dumps(artifact), encoding="utf8")
        model = model_loader.load(self.project)
        check = model.typed_components["CMP-FIFO"]["instanceCheck"]
        self.assertEqual(check["status"], "mismatch")
        self.assertIn("rd_data", check["missingPorts"])
        self.assertIn("LNG-004", {d["ruleId"] for d in model.diagnostics})

        top.write_text(source.replace(".WIDTH(WIDTH)", ".WIDTH(WIDTH + 8)"), encoding="utf8")
        artifact["contentHash"] = sha256(top.read_bytes()).hexdigest()
        (self.project / ".sael/artifacts/ART-FIFO-TOP.json").write_text(
            json.dumps(artifact), encoding="utf8")
        model = model_loader.load(self.project)
        check = model.typed_components["CMP-FIFO"]["instanceCheck"]
        self.assertTrue(check["parameterMismatch"])
        self.assertEqual(check["parameters"]["WIDTH"], 40)
        self.assertIn("LNG-002", {d["ruleId"] for d in model.diagnostics})

    def test_invalid_override_and_unknown_width_are_diagnostics(self):
        config = model_loader.read_object(self.project_path)
        config["profiles"][0]["parameterOverrides"]["WIDTH"] = "0"
        self.project_path.write_text(json.dumps(config), encoding="utf8")
        model = model_loader.load(self.project)
        self.assertIn("LNG-002", {d["ruleId"] for d in model.diagnostics})

        component = self.component()
        component["extensions"]["semiconductor"]["ports"][3]["dataType"]["widthExpr"] = "MISSING_W"
        self.write_component(component)
        model = model_loader.load(self.project)
        self.assertIn("LNG-004", {d["ruleId"] for d in model.diagnostics})

    def test_unknown_profile_override_warns_unless_parameter_set_is_complete(self):
        config = model_loader.read_object(self.project_path)
        config["profiles"][0]["parameterOverrides"]["UNMODELED"] = "3"
        self.project_path.write_text(json.dumps(config), encoding="utf8")
        component = self.component()
        component["extensions"]["semiconductor"]["parametersComplete"] = False
        self.write_component(component)
        model = model_loader.load(self.project)
        diagnostic = next(d for d in model.diagnostics if d["message"].endswith("UNMODELED"))
        self.assertEqual(diagnostic["severity"], "warning")
        self.assertFalse(diagnostic["blocking"])

        component = self.component()
        component["extensions"]["semiconductor"]["parametersComplete"] = True
        self.write_component(component)
        model = model_loader.load(self.project)
        diagnostic = next(d for d in model.diagnostics if d["message"].endswith("UNMODELED"))
        self.assertTrue(diagnostic["blocking"])


if __name__ == "__main__":
    unittest.main()
