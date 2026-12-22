from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import elaboration
import elaborated_design as ed


def compile_text(text, tops=("top",)):
    data = dict(sources=[dict(id="A", path="t.sv", text=text)], includes=[], tops=list(tops),
                defines={}, parameters={}, includeDirs=[], hasIncludes=False)
    return elaboration.compile_profile(data)


class PipelineTests(unittest.TestCase):
    def state(self, result):
        return {r["stage"]: r["state"] for r in ed.stage_report(result)}

    def test_cycles(self):
        self.assertEqual(ed.include_cycles({"a": ["b"], "b": ["a"]}), [["a", "b", "a"]])
        self.assertEqual(ed.include_cycles({"a": ["b"], "b": ["c"]}), [])
        self.assertEqual(ed.include_cycles({"a": ["a"]}), [["a", "a"]])

    def test_clean_run_publishes_and_unsupported_stages_are_not_done(self):
        result = compile_text("module leaf; endmodule\nmodule top; leaf u(); endmodule\n")
        st = self.state(result)
        self.assertEqual((st[1], st[3], st[5], st[9]), ("done",) * 4)
        self.assertEqual((st[2], st[7], st[8]), ("unsupported",) * 3)
        self.assertEqual(st[6], "partial")
        current, outcome = ed.publish(None, result)
        self.assertIs(current, result)
        self.assertTrue(outcome["published"])

    def test_failure_protects_previous_snapshot(self):
        old = compile_text("module top; endmodule\n")
        bad = compile_text("module top; missing u(); endmodule\n")
        current, outcome = ed.publish(old, bad)
        self.assertIs(current, old)
        self.assertFalse(outcome["published"])
        self.assertTrue(outcome["protected"])
        self.assertEqual(self.state(bad)[9], "failed")
        self.assertTrue(any(s["kind"] == "module" for s in outcome["failedScopes"]))

    def test_unresolved_package_is_partial_and_not_published(self):
        partial = compile_text("module top; import nopkg::*; endmodule\n")
        self.assertEqual(partial["status"], "partial", partial.get("diagnostics"))
        self.assertEqual(self.state(partial)[4], "partial")
        current, outcome = ed.publish("old", partial)
        self.assertEqual(current, "old")
        self.assertEqual(outcome["failedScopes"][0]["kind"], "package")

    def test_include_cycle_blocks_publication(self):
        result = dict(status="elaborated", items=[], includeEdges={"a": ["b"], "b": ["a"]})
        self.assertFalse(ed.publishable(result))
        self.assertEqual(self.state(result)[1], "failed")
        self.assertEqual(ed.failed_scopes(result)[0]["kind"], "include_cycle")

    def test_limit_is_partial(self):
        result = dict(status="limit", truncated=True, diagnostics="Hierarchy depth exceeded", items=[])
        self.assertEqual(self.state(result)[5], "partial")
        self.assertFalse(ed.publishable(result))


if __name__ == "__main__":
    unittest.main()
