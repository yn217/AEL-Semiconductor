"""Focused #325 tests for source-bound memory candidates."""
import unittest
from types import SimpleNamespace

from test_memory_contract_model import memory, port, rule
from sael.core.memory_scoped_contract_candidate import check_scoped_memory_candidates, check_project_memory_candidates


def records():
    return [memory(), port("P-A"), port("P-B"), rule()]


def check(values, **overrides):
    scope = dict(snapshot="SNAP-1", profile="p1", instance_path=["top", "u_ram"], anchor_ids={"ANC-1"})
    scope.update(overrides)
    return check_scoped_memory_candidates(values, **scope)


class ScopedMemoryCandidateTest(unittest.TestCase):
    def test_project_catalog_rejects_stale_sources_and_unknown_instances(self):
        model = SimpleNamespace(snapshot_id='SNAP-1', profile='p1', resolved={'ANC-1'},
            anchor_spans={'ANC-1': {'startLine': 1}}, stale=set(), records={
                'ANC-1': dict(kind='Anchor', artifact='ART-1'), 'ART-1': dict(kind='Artifact')})
        path = ['top', 'u_ram']
        result = check_project_memory_candidates(records(), model, instance_path=path, instance_paths={tuple(path)})
        self.assertEqual((result['status'], result['instanceStatus']), ('candidate', 'resolved'))
        model.stale.add('ART-1')
        result = check_project_memory_candidates(records(), model, instance_path=path, instance_paths=set())
        self.assertEqual(result['accepted'], [])
        self.assertIn('unresolved_anchor', {p['code'] for p in result['problems']})
        self.assertEqual(result['instanceStatus'], 'unresolved')

    def test_unknown_results_are_preserved(self):
        values = records()
        values[-1]["readResult"] = "unknown"
        result = check(values)
        self.assertEqual(result["status"], "candidate")
        self.assertEqual(result["accepted"][-1]["readResult"], "unknown")
        self.assertIsNone(result["accepted"][-1]["priority"])
        self.assertFalse(result["approved"])
        self.assertEqual(len(check(values, anchor_ids=None)["uncheckedAnchors"]), 4)

    def test_scope_and_anchor_failures_do_not_publish_partial_graph(self):
        for scope in (dict(snapshot="SNAP-2"), dict(profile="p2"),
                      dict(instance_path=["top", "other"]), dict(anchor_ids=set())):
            with self.subTest(scope=scope):
                result = check(records(), **scope)
                self.assertEqual(result["status"], "invalid")
                self.assertEqual(result["accepted"], [])
                self.assertTrue(result["problems"])

    def test_schema_and_graph_errors(self):
        values = records()
        values[-1]["readResult"] = "guess"
        self.assertEqual(check(values)["problems"][0]["code"], "schema")
        values = records()
        values[0]["bankCount"] = 3
        self.assertTrue(check(values)["problems"])
        values = records()
        values[-1]["operationPair"] = ["write", "write"]
        self.assertTrue(check(values)["problems"])
        self.assertEqual(check(values)["accepted"], [])

    def test_missing_inputs_are_unknown(self):
        self.assertEqual(check([], snapshot="")["status"], "unknown")
        self.assertEqual(check([])["status"], "unknown")
        self.assertEqual(check([None])["problems"][0]["code"], "schema")


if __name__ == "__main__":
    unittest.main()
