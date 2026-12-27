from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import uvm_adapter as uvm
from source_index import open_source


class UvmTests(unittest.TestCase):
    def test_static_structure(self):
        result = uvm.inspect(open_source(ROOT / "tests/fixtures/uvm_example.sv"))
        self.assertEqual(result["parseDiagnostics"], 0)
        self.assertFalse(result["macrosExpanded"])
        classes = {r["name"]: r for r in result["items"] if r["kind"] == "class"}
        self.assertEqual(classes["fifo_driver"]["role"], "uvm_driver")
        self.assertEqual(classes["fifo_seq"]["role"], "uvm_sequence")
        calls = [r for r in result["items"] if r["kind"] == "call"]
        self.assertTrue(any(r["category"] == "config" for r in calls))
        self.assertTrue(any(r["scope"] == "fifo_pkg.fifo_seq.body" and r["category"] == "sequence" for r in calls))
        macro = next(r for r in result["items"] if r.get("arguments") == "(fifo_driver)")
        self.assertEqual(macro["scope"], "fifo_pkg.fifo_driver")
        self.assertEqual(uvm.page(result, kind="covergroup")["total"], 1)
        self.assertEqual(uvm.page(result, search="fifo_driver", kind="class")["total"], 1)

    def test_independent_bus_fixture_structure_matches_the_source_text(self):
        """L06 / REM-038: a second, differently shaped fixture, checked against the raw source lines."""
        path = ROOT / "tests/fixtures/uvm_bus_example.sv"
        lines = path.read_text(encoding="utf8").splitlines()
        result = uvm.inspect(open_source(path))
        self.assertEqual((result["parseDiagnostics"], result["level"], result["macrosExpanded"]), (0, "syntax_only", False))
        self.assertTrue(result["conditional"])  # the `ifdef block is reported, not evaluated
        def line_of(pattern):
            hits = [i + 1 for i, text in enumerate(lines) if re.search(pattern, text)]
            self.assertEqual(len(hits), 1, pattern)
            return hits[0]
        classes = {r["name"]: r for r in result["items"] if r["kind"] == "class"}
        expected = {"bus_txn": "uvm_sequence_item", "bus_base_seq": "uvm_sequence", "bus_burst_seq": "uvm_sequence",
                    "bus_monitor": "uvm_monitor", "bus_agent": "uvm_agent", "bus_scoreboard": "uvm_scoreboard",
                    "bus_cov": "uvm_subscriber", "bus_env": "uvm_env", "bus_extra_test": "uvm_test"}
        # bus_burst_seq extends a local class: the adapter resolves roles through local bases on purpose
        # (docs/55 does not specify this, so it is pinned here as current behaviour, not as a requirement).
        self.assertEqual({name: row["role"] for name, row in classes.items()}, expected)
        for name in expected:
            self.assertEqual(classes[name]["span"]["startLine"], line_of(rf"^\s*class {name}\b"), name)
        covergroups = {r["name"]: r for r in result["items"] if r["kind"] == "covergroup"}
        self.assertEqual(sorted(covergroups), ["cg_addr", "cg_len"])
        self.assertTrue(all(r["scope"] == "bus_pkg.bus_cov" for r in covergroups.values()))
        points = sorted(r["name"] for r in result["items"] if r["kind"] == "coverpoint")
        self.assertEqual(points, ["addr[3:0]", "addr[7:4]", "len"])
        self.assertEqual({r["label"]: r["scope"] for r in result["items"] if r["kind"] == "coverpoint"},
                         {"cp_low": "bus_pkg.bus_cov.cg_addr", "cp_high": "bus_pkg.bus_cov.cg_addr",
                          "cp_len": "bus_pkg.bus_cov.cg_len"})
        macros = [r for r in result["items"] if r["kind"] == "macro"]
        by_name = {}
        for row in macros:
            by_name.setdefault(row["name"], []).append(row)
        # registration macros are recognised by name; the others stay explicitly unexpanded.
        self.assertTrue(all(r["category"] == "registration" for n in ("uvm_component_utils", "uvm_object_utils",
                                                                       "uvm_object_utils_begin") for r in by_name[n]))
        self.assertEqual({r["category"] for n in ("uvm_do", "uvm_info", "uvm_field_int", "uvm_object_utils_end")
                          for r in by_name[n]}, {"unexpanded"})
        self.assertEqual(by_name["uvm_do"][0]["scope"], "bus_pkg.bus_base_seq")
        self.assertEqual(by_name["uvm_do"][0]["span"]["startLine"], line_of(r"`uvm_do\(t\)"))
        self.assertNotIn("BUS_DEPTH", {r["name"] for r in macros})  # `define is a directive, not a macro use
        factory = [r for r in result["items"] if r["kind"] == "call" and r["category"] == "factory"]
        self.assertEqual([r["scope"] for r in factory], ["bus_pkg.bus_agent.build_phase"])
        # Nothing in the inventory is run evidence: only syntax and unexpanded macro names.
        self.assertFalse(any("verified" in r or "executed" in r for r in result["items"]))
        self.assertEqual(uvm.page(result, kind="class")["total"], 9)

    def test_every_scope_links_to_an_enclosing_source_span(self):
        """L06 / REM-038: scope (hierarchy) must resolve to a declaration whose source span contains the item."""
        def key(span, which):
            return (span[which + "Line"], span[which + "Column"])
        for name in ("uvm_example.sv", "uvm_bus_example.sv"):
            result = uvm.inspect(open_source(ROOT / "tests/fixtures" / name))
            decls = {}
            for r in result["items"]:
                if r["kind"] in ("class", "task", "function", "covergroup"):
                    decls.setdefault(".".join(filter(None, (r["scope"], r["name"]))), []).append(r)
            scoped = [r for r in result["items"] if r["scope"]]
            self.assertTrue(scoped, name)
            for r in scoped:
                owners = decls.get(r["scope"])
                if owners is None:
                    # package scope has no declaration row; only the leading segment may be unresolved
                    self.assertNotIn(".", r["scope"], (name, r["scope"]))
                    continue
                self.assertTrue(any(key(o["span"], "start") <= key(r["span"], "start")
                                    and key(r["span"], "end") <= key(o["span"], "end") for o in owners),
                                (name, r["kind"], r.get("name"), r["scope"]))

    def test_conditional_and_comments_are_conservative(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.sv"
            path.write_text('// `fake()\n`ifdef ENABLE\nclass child extends uvm_test;\n'
                            '`uvm_component_utils(child)\nendclass\n`endif\n', encoding="utf8")
            result = uvm.inspect(open_source(path))
            self.assertTrue(result["conditional"])
            names = [r["name"] for r in result["items"] if r["kind"] == "macro"]
            self.assertEqual(names, ["uvm_component_utils"])
            child = next(r for r in result["items"] if r["kind"] == "class")
            self.assertEqual(child["span"]["startLine"], 3)


if __name__ == "__main__":
    unittest.main()
