from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from coverage_adapter import normalize_report


class CoverageAdapterBoundaryTest(unittest.TestCase):
    def test_empty_non_list_collections_are_rejected(self):
        for bad in ({}, '', None, False):
            with self.assertRaises(ValueError):
                normalize_report(self.report(bad), 'S', 'P')
            scope = self.scope()
            scope['measurements'] = bad
            result = normalize_report(self.report([scope]), 'S', 'P')
            self.assertEqual(result['scopes'], [])
            self.assertTrue(result['rejected'])

    def report(self, scopes, provenance="tool"):
        return dict(kind="coverage", snapshotId="S", profileId="P", runId="R",
                    provenance=provenance, scopes=scopes)

    def scope(self):
        return dict(definitionDigest="D", instanceRef="I",
                    bins=[dict(id="B", kind="normal", atLeast=1)],
                    measurements=[dict(runId="R", definitionDigest="D", instanceRef="I",
                                       binRef="B", status="measured", hitCount=1)])

    def test_not_implemented_provenance_never_counts_hits(self):
        result = normalize_report(self.report([self.scope()], "not_implemented"), "S", "P")
        self.assertFalse(result["countable"])
        self.assertEqual(result["scopes"][0]["normal"]["knownCovered"], 0)

    def test_unknown_provenance_cannot_promote_hits(self):
        for provenance in ('unknown', 'unverified', 'simulation-ish', None):
            result = normalize_report(self.report([self.scope()], provenance), 'S', 'P')
            self.assertFalse(result['countable'])
            self.assertEqual(result['scopes'][0]['normal']['knownCovered'], 0)

    def test_malformed_scope_is_rejected_without_losing_valid_siblings(self):
        bad = self.scope()
        bad["measurements"][0]["binRef"] = []
        result = normalize_report(self.report([dict(self.scope(), definitionDigest=[]), bad, self.scope()]), "S", "P")
        self.assertEqual(len(result["rejected"]), 2)
        self.assertEqual(len(result["scopes"]), 1)
