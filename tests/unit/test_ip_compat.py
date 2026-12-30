import copy
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import ip_compat
import model_loader
from ip_compat import compare_releases

A = {"ipId": "fifo", "releaseId": "A",
     "ports": [{"name": "clk", "direction": "input", "width": 1, "type": "logic"},
               {"name": "din", "direction": "input", "width": 8, "type": "logic"},
               {"name": "dout", "direction": "output", "width": 8, "type": "logic"}],
     "parameters": [{"name": "DEPTH", "default": 8, "type": "int"}],
     "domains": [{"name": "core", "kind": "clock", "clock": "clk", "reset": "rst_n"}]}


def variant(**edit):
    b = copy.deepcopy(A)
    b["releaseId"] = "B"
    b.update(edit)
    return b


class IpCompatTest(unittest.TestCase):
    def test_record_is_versioned_and_never_overwrites(self):
        report = compare_releases(A, variant())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "record.json"
            ip_compat.write_record(path, report)
            original = path.read_bytes()
            record = json.loads(original)
            self.assertEqual(record["schema"], "ip-compat-record/v1")
            self.assertEqual(record["reportDigest"], ip_compat.release_digest(record["report"]))
            self.assertEqual(record["reviewStatus"], "pending")
            with self.assertRaises(FileExistsError):
                ip_compat.write_record(path, report)
            self.assertEqual(path.read_bytes(), original)

    def test_identical_content_new_release_is_scoped_only(self):
        r = compare_releases(A, variant())
        self.assertEqual(r["status"], "compatible_scoped")
        self.assertFalse(r["approved"])
        self.assertFalse(r["autoReplace"])

    def test_parameter_default_change_is_unknown_not_compatible(self):
        b = variant(parameters=[{"name": "DEPTH", "default": 12, "type": "int"}])
        r = compare_releases(A, b)
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(r["axes"]["parameters"][0]["fields"]["default"], {"old": 8, "new": 12})

    def test_port_width_change_incompatible(self):
        ports = copy.deepcopy(A["ports"])
        ports[1]["width"] = 16
        self.assertEqual(compare_releases(A, variant(ports=ports))["status"], "incompatible_candidate")

    def test_new_required_input_incompatible_but_optional_ok(self):
        extra = {"name": "en", "direction": "input", "width": 1, "type": "logic"}
        self.assertEqual(compare_releases(A, variant(ports=A["ports"] + [extra]))["status"],
                         "incompatible_candidate")
        extra = dict(extra, required=False)
        self.assertEqual(compare_releases(A, variant(ports=A["ports"] + [extra]))["status"], "unknown")

    def test_domain_change_incompatible(self):
        d = [{"name": "core", "kind": "clock", "clock": "clk", "reset": "arst"}]
        self.assertEqual(compare_releases(A, variant(domains=d))["status"], "incompatible_candidate")

    def test_same_release_id_changed_content_rejected(self):
        b = variant(parameters=[{"name": "DEPTH", "default": 16, "type": "int"}])
        b["releaseId"] = "A"
        self.assertEqual(compare_releases(A, b)["status"], "incompatible_candidate")

    def test_missing_axis_and_different_ip_unknown(self):
        b = variant()
        del b["domains"]
        self.assertEqual(compare_releases(A, b)["status"], "unknown")
        self.assertEqual(compare_releases(A, variant(ipId="other"))["status"], "unknown")

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            compare_releases(A, {"ipId": "fifo"})
        with self.assertRaises(ValueError):
            compare_releases(A, variant(ports=[{"name": "x"}, {"name": "x"}]))

    def test_unresolved_type_is_unknown_not_compatible(self):
        old = dict(A, ports=[dict(p, type=None) for p in A["ports"]])
        new = variant(ports=[dict(p, type=None) for p in A["ports"]])
        r = compare_releases(old, new)
        self.assertEqual(r["status"], "unknown")
        self.assertIn("not compared", r["reasons"][0])

    def test_equal_unknown_interface_fields_do_not_establish_compatibility(self):
        for axis, field in (("ports", "width"), ("ports", "direction"),
                            ("domains", "clock"), ("domains", "reset")):
            with self.subTest(axis=axis, field=field):
                items = copy.deepcopy(A[axis])
                items[0][field] = None
                old = dict(A, **{axis: items})
                new = variant(**{axis: items})
                self.assertEqual(compare_releases(old, new)["status"], "unknown")

    def test_record_status_not_run_stale_and_current(self):
        record = ip_compat.compatibility_record(compare_releases(A, variant()))
        self.assertEqual(ip_compat.record_status(None, A, variant()), "not_run")
        self.assertEqual(ip_compat.record_status(record, A, variant()), "compatible_scoped")
        changed = variant(parameters=[{"name": "DEPTH", "default": 16, "type": "int"}])
        self.assertEqual(ip_compat.record_status(record, A, changed), "stale")

    def test_performance_physical_and_consumer_checks_not_run(self):
        r = compare_releases(A, variant())
        self.assertEqual(r["axisStatus"], {"functional": "compatible_scoped",
                                           "performance": "not_run", "physical": "not_run"})
        self.assertEqual(r["consumerChecks"], {"stimulusAcceptance": "not_run",
                                               "observationContract": "not_run"})
        self.assertIn("fwAbi", r["notCompared"])

    def test_compatibility_scope_binds_releases_and_consumer_refs(self):
        consumer = {"consumerProfileRef": "cp-1", "obligationRefs": ["ob-2", "ob-1"], "assumptionRefs": ["as-1"]}
        r = compare_releases(A, variant(), consumer)
        scope = r["compatibilityScope"]
        self.assertEqual(scope["oldReleaseRef"], r["oldRelease"]["digest"])
        self.assertEqual(scope["newReleaseRef"], r["newRelease"]["digest"])
        self.assertEqual(scope["obligationRefs"], ["ob-1", "ob-2"])
        self.assertEqual(scope["scopeDigest"], ip_compat.release_digest({k: v for k, v in scope.items()
                                                                          if k != "scopeDigest"}))
        other = compare_releases(A, variant(), {"consumerProfileRef": "cp-2"})["compatibilityScope"]
        self.assertNotEqual(other["scopeDigest"], scope["scopeDigest"])

    def test_compatibility_scope_rejects_malformed_refs(self):
        with self.assertRaises(ValueError):
            compare_releases(A, variant(), {"assumptionRefs": "as-1"})
        with self.assertRaises(ValueError):
            compare_releases(A, variant(), {"obligationRefs": [""]})
        with self.assertRaises(ValueError):
            compare_releases(A, variant(), {"consumerProfileRef": 3})


ROOT =Path(__file__).resolve().parents[2]
DOMAINS = [{"name": "core", "kind": "clock", "clock": "clk", "reset": "rst_n"}]


class IpCompatRealProjectTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.old = shutil.copytree(ROOT / "examples/sync_fifo", Path(temp.name) / "old")
        self.new = shutil.copytree(ROOT / "examples/sync_fifo", Path(temp.name) / "new")
        self.rtl = self.new / "rtl/sync_fifo.sv"

    def edit_new(self, old, new):
        text = self.rtl.read_text("utf8")
        self.assertIn(old, text)
        self.rtl.write_text(text.replace(old, new), "utf8")

    def run_cli(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = ip_compat.main(["--old-project", str(self.old), "--new-project", str(self.new),
                                   "--module", "sync_fifo", "--old-release", "A", "--new-release", "B",
                                   *extra])
        return code, out.getvalue(), err.getvalue()

    def models(self):
        return model_loader.load(self.old), model_loader.load(self.new)

    def test_identical_rtl_without_domains_is_unknown_and_not_compared(self):
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn("status: unknown", out)
        self.assertIn("domains: not provided (not compared)", out)
        self.assertIn("approved=False", out)

    def test_identical_rtl_with_declared_domains_is_scoped_only(self):
        old, new = self.models()
        r = ip_compat.compare_projects(old, new, "sync_fifo", "A", "B", old_domains=DOMAINS,
                                       new_domains=DOMAINS)
        self.assertEqual(r["status"], "compatible_scoped")
        self.assertFalse(r["autoReplace"])
        self.assertFalse(r["approved"])
        self.assertEqual(r["axes"], {"ports": [], "parameters": [], "domains": []})

    def test_parameter_default_change_shown_from_real_rtl(self):
        self.edit_new("parameter int DEPTH = 8", "parameter int DEPTH = 16")
        old, new = self.models()
        r = ip_compat.compare_projects(old, new, "sync_fifo", "A", "B", old_domains=DOMAINS,
                                       new_domains=DOMAINS)
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(r["axes"]["parameters"][0]["fields"]["default"], {"old": 8, "new": 16})
        self.assertIn("parameters: DEPTH changed", ip_compat.render_text(r))

    def test_port_removed_in_real_rtl_is_incompatible_and_old_model_untouched(self):
        before = (self.old / "rtl/sync_fifo.sv").read_bytes()
        self.edit_new("  output logic             rd_valid,\n", "")
        old, new = self.models()
        r = ip_compat.compare_projects(old, new, "sync_fifo", "A", "B", old_domains=DOMAINS,
                                       new_domains=DOMAINS)
        self.assertEqual(r["status"], "incompatible_candidate")
        self.assertEqual([d["name"] for d in r["axes"]["ports"]], ["rd_valid"])
        self.assertEqual((self.old / "rtl/sync_fifo.sv").read_bytes(), before)

    def test_port_signedness_change_in_real_rtl_is_incompatible(self):
        self.edit_new("input  logic [WIDTH-1:0] wr_data", "input  logic signed [WIDTH-1:0] wr_data")
        old, new = self.models()
        r = ip_compat.compare_projects(old, new, "sync_fifo", "A", "B", old_domains=DOMAINS,
                                       new_domains=DOMAINS)
        self.assertEqual(r["status"], "incompatible_candidate")
        self.assertEqual(r["axes"]["ports"][0]["fields"]["type"],
                         {"old": "logic [WIDTH-1:0]", "new": "logic signed [WIDTH-1:0]"})

    def test_parameter_type_only_change_in_real_rtl_is_unknown(self):
        self.edit_new("parameter int DEPTH = 8", "parameter logic [7:0] DEPTH = 8")
        old, new = self.models()
        r = ip_compat.compare_projects(old, new, "sync_fifo", "A", "B", old_domains=DOMAINS,
                                       new_domains=DOMAINS)
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(r["axes"]["parameters"][0]["fields"]["type"], {"old": "int", "new": "logic [7:0]"})

    def test_same_release_id_identical_content_is_not_rejected(self):
        old, new = self.models()
        r = ip_compat.compare_projects(old, new, "sync_fifo", "A", "A", old_domains=DOMAINS,
                                       new_domains=DOMAINS)
        self.assertEqual(r["status"], "compatible_scoped")

    def test_body_only_change_with_same_release_id_is_rejected(self):
        self.edit_new("module sync_fifo", "// body-only edit\nmodule sync_fifo")
        old, new = self.models()
        r = ip_compat.compare_projects(old, new, "sync_fifo", "A", "A", old_domains=DOMAINS,
                                       new_domains=DOMAINS)
        self.assertEqual(r["status"], "incompatible_candidate")
        self.assertIn("immutable release violated", r["reasons"][0])

    def test_json_cli_output(self):
        code, out, _ = self.run_cli("--format", "json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["schema"], "ip-compat-check/v0")

    def test_unknown_module_and_bad_domains_file_exit_nonzero(self):
        old, new = self.models()
        with self.assertRaises(ValueError):
            ip_compat.compare_projects(old, new, "no_such_module", "A", "B")
        code, _, err = self.run_cli("--old-domains", str(self.old / "missing.json"))
        self.assertEqual(code, 2)
        self.assertIn("error", err)


if __name__ == "__main__":
    unittest.main()

class MissingAxisTest(unittest.TestCase):
    def test_missing_parameters_are_not_reported_as_removed(self):
        new = variant()
        del new["parameters"]
        r = compare_releases(A, new)
        self.assertEqual(r["status"], "unknown")
        self.assertEqual(r["axes"]["parameters"], [])
        self.assertIn("parameters", r["missingAxes"])
        new["parameters"] = None
        self.assertEqual(compare_releases(A, new)["status"], "unknown")
