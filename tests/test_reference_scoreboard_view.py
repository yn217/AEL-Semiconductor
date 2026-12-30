"""Independent docs/64 view expectations for scoped, manual references and evidence."""
import tests  # checkout bootstrap
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reference_scoreboard as sb


def entry(rid, kind, refs=(), snapshot="S1", profile="P1"):
    return dict(id=rid, kind=kind, refs=list(refs), snapshotId=snapshot, profileId=profile)


class ReferenceViewTests(unittest.TestCase):
    def test_bidirectional_reference_chain_and_unresolved(self):
        entries = [entry("A", "source", ["F"]), entry("F", "formula", ["M"]),
                   entry("M", "monitor", ["S"]), entry("S", "scoreboard", ["E", "X"]),
                   entry("E", "expected"), entry("X", "actual", snapshot="S2")]
        result = sb.view(dict(referenceEntries=entries), [], [], None, "S1", "P1")["references"]
        links = {row["id"]: row["links"] for row in result["entries"]}
        self.assertEqual(links, {"A": ["F"], "F": ["A", "M"], "M": ["F", "S"],
                                 "S": ["E", "M"], "E": ["S"]})
        self.assertEqual(result["excluded"], ["X"])
        self.assertEqual(result["dangling"], [dict(source="S", ref="X")])

    def test_duplicate_and_untyped_links_rejected(self):
        for entries in ([entry("A", "source"), entry("A", "code")],
                        [entry("A", "invented")], [dict(entry("A", "source"), refs="B")]):
            with self.assertRaises(ValueError):
                sb.reference_graph(entries, "S1", "P1")

    def test_other_profile_and_unknown_execution_never_count(self):
        graph = sb.reference_graph([entry("A", "source", profile="P2")], "S1", "P1")
        self.assertEqual(graph["entries"], [])
        ev = dict(id="E", status="unrecognized", snapshotId="S1", profileId="P1", modelVersionDigest="v1")
        self.assertEqual(sb.classify_evidence(ev, dict(versionDigest="v1"), "S1", "P1")["state"], "unknown")
        self.assertEqual(sb.summarize_actuals([ev])["executed"], [])

    def test_model_context_mismatch_is_rejected(self):
        for model in (dict(snapshotId="S2"), dict(profileId="P2")):
            with self.assertRaises(ValueError):
                sb.view(model, [], [], None, "S1", "P1")

    def test_malformed_independence_cannot_report_no_dependency(self):
        model = dict(sharedImplementationDigests=[], derivedFromDut="false", rtlDependencies=[])
        self.assertEqual(sb.assess_independence(model, [])["status"], "unknown")
        model.update(derivedFromDut=False, sharedImplementationDigests=[None])
        self.assertEqual(sb.assess_independence(model, [])["status"], "unknown")
    def test_viewer_comparison_dependencies_are_served(self):
        from sael.server.viewer_paths import resolve_static
        for path in ("/features/workflow/comparison-layout.mjs", "/components/information-priority.mjs",
                     "/components/review-navigation.mjs"):
            resolved = resolve_static(path)
            self.assertTrue(resolved)
            self.assertTrue((Path(__file__).resolve().parents[1] / "viewer" / resolved).is_file())


if __name__ == "__main__":
    unittest.main()
