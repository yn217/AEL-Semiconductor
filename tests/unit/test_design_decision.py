"""EXT-101 (#218): design decision read records. Candidate contract, provisional fixtures."""
import copy
import sys
import unittest
import json
import tempfile
from types import SimpleNamespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import design_decision as dd

BASE = {
    "kind": "DesignDecision", "id": "DD-FIFO-FULL", "revision": 1, "owner": "designer", "title": "Full write policy",
    "profileId": "RTL", "componentRef": "SYNC_FIFO", "instancePath": None, "assumptionRefs": ["ASM-1"],
    "question": "Write when full?",
    "alternatives": [
        {"id": "ALT-DROP", "description": "Reject write", "tradeoffs": "", "disposition": "selected"},
        {"id": "ALT-OVER", "description": "Overwrite", "tradeoffs": "loses data", "disposition": "rejected"}],
    "selectedAlternativeId": "ALT-DROP", "rationale": "data must not be lost",
    "requirementRefs": ["REQ-FIFO-1"], "sourceAnchorRefs": ["ANC-1"], "supersedesRef": None,
}


def make(**kw):
    d = copy.deepcopy(BASE)
    d.update(kw)
    return d


class DesignDecision(unittest.TestCase):
    def test_missing_predecessor_cannot_establish_current_chain(self):
        first = make(id='DD-A', supersedesRef={'id': 'DD-MISSING', 'revision': 1})
        second = make(id='DD-B', supersedesRef={'id': 'DD-A', 'revision': 1})
        result = dd.read_records([first, second])
        self.assertEqual({r['id']: r['version'] for r in result['rows']},
                         {'DD-A': 'unknown', 'DD-B': 'unknown'})
        self.assertTrue(any(d['status'] == 'unresolved' for d in result['diagnostics']))

    def test_normal_fields_are_separate(self):
        out = dd.read_records([make()], [{"id": "REQ-FIFO-1"}])
        row = out["rows"][0]
        self.assertEqual((row["decision"], row["rationale"], row["sourceAnchorRefs"]), ("Reject write", "data must not be lost", ["ANC-1"]))
        self.assertEqual(row["rejected"], [{"id": "ALT-OVER", "reason": "loses data"}])
        self.assertEqual((row["version"], row["approval"], out["diagnostics"]), ("current", "not_evaluated", []))

    def test_old_and_current_revisions_distinguished(self):
        new = make(revision=2, supersedesRef={"id": "DD-FIFO-FULL", "revision": 1})
        rows = dd.read_records([make(), new])["rows"]
        self.assertEqual([(r["revision"], r["version"]) for r in rows], [(2, "current"), (1, "superseded")])

    def test_undecided_and_unknown_rationale(self):
        d = make(selectedAlternativeId=None, rationale="unknown")
        d["alternatives"][0]["disposition"] = "deferred"
        row = dd.read_records([d])["rows"][0]
        self.assertEqual((row["decision"], row["rationaleConfirmed"]), ("undecided", False))

    def test_invalid_cases_reported_not_displayed(self):
        bad_rej = make()
        bad_rej["alternatives"][1]["tradeoffs"] = ""
        two = make()
        two["alternatives"][1]["disposition"] = "selected"
        cases = [bad_rej, two, make(selectedAlternativeId="ALT-OVER"), make(rationale=""), make(extra=1),
                 make(supersedesRef={"id": "DD-FIFO-FULL", "revision": 1})]
        out = dd.read_records(cases)
        self.assertEqual(out["rows"], [])
        self.assertEqual(len(out["diagnostics"]), 6)

    def test_approval_input_cannot_forge_approved(self):
        self.assertEqual(dd.read_records([make()])["rows"][0]["approval"], "not_evaluated")
        out = dd.read_records([make(approval="approved")])
        self.assertEqual(out["rows"], [])
        self.assertEqual(out["diagnostics"][0]["status"], "invalid")

    def test_duplicate_revision_reported(self):
        out = dd.read_records([make(), make()])
        self.assertEqual(out["rows"], [])
        self.assertTrue(any(g["errors"] == ["duplicate revision"] for g in out["diagnostics"]))

    def test_invalid_latest_revision_does_not_promote_older_record(self):
        out = dd.read_records([make(), make(revision=2, selectedAlternativeId="missing")])
        self.assertEqual(out["rows"][0]["version"], "superseded")
        self.assertEqual(out["diagnostics"][0]["status"], "invalid")

    def test_unresolved_requirement_ref_diagnosed_and_requirements_untouched(self):
        reqs = [{"id": "OTHER"}]
        snapshot = copy.deepcopy(reqs)
        row = dd.read_records([make()], reqs)["rows"][0]
        self.assertEqual(row["unresolvedRequirementRefs"], ["REQ-FIFO-1"])
        self.assertEqual(reqs, snapshot)

    def test_empty_requirement_inventory_is_not_an_unchecked_inventory(self):
        row = dd.read_records([make()], iter(()))['rows'][0]
        self.assertEqual(row['unresolvedRequirementRefs'], ['REQ-FIFO-1'])

    def test_reference_resolution_and_alternatives_are_exposed(self):
        row = dd.read_records([make()], [{'id': 'REQ-FIFO-1'}], [])['rows'][0]
        self.assertEqual(row['unresolvedSourceAnchorRefs'], ['ANC-1'])
        self.assertEqual(row['question'], 'Write when full?')
        self.assertEqual(row['alternatives'][1]['disposition'], 'rejected')
        self.assertEqual(row['approval'], 'not_evaluated')
        self.assertFalse(row['rationaleConfirmed'])
        self.assertTrue(row['rationaleKnown'])

    def test_cross_id_supersedes_marks_target_old(self):
        newer = make(id='DD-NEW', supersedesRef={'id': 'DD-FIFO-FULL', 'revision': 1})
        rows = dd.read_records([make(), newer])['rows']
        self.assertEqual({r['id']: r['version'] for r in rows},
                         {'DD-FIFO-FULL': 'superseded', 'DD-NEW': 'current'})

    def test_cross_id_cycle_and_component_mismatch_are_not_displayed(self):
        first = make(supersedesRef={'id': 'DD-OTHER', 'revision': 1})
        second = make(id='DD-OTHER', supersedesRef={'id': 'DD-FIFO-FULL', 'revision': 1})
        result = dd.read_records([first, second])
        self.assertEqual(result['rows'], [])
        self.assertEqual(len(result['diagnostics']), 2)
        second = make(id='DD-OTHER', componentRef='OTHER')
        result = dd.read_records([first, second])
        self.assertEqual([r['id'] for r in result['rows']], ['DD-OTHER'])

    def test_scope_fields_are_required_and_typed(self):
        scoped = make(instancePath="u_fifo")
        self.assertEqual(dd.validate(scoped), [])
        missing = copy.deepcopy(BASE)
        del missing["profileId"]
        self.assertTrue(dd.validate(missing))
        self.assertTrue(dd.validate(make(assumptionRefs="ASM-1")))

    def test_supersedes_requires_same_scope(self):
        old = make(instancePath="u_fifo")
        same = make(revision=2, instancePath="u_fifo", supersedesRef={"id": "DD-FIFO-FULL", "revision": 1})
        self.assertEqual([r["version"] for r in dd.read_records([old, same])["rows"]], ["current", "superseded"])
        other = make(revision=2, instancePath="u_other", supersedesRef={"id": "DD-FIFO-FULL", "revision": 1})
        result = dd.read_records([old, other])
        self.assertEqual([r["revision"] for r in result["rows"]], [1])
        self.assertIn("supersedesRef cycle or scope mismatch", result["diagnostics"][0]["errors"])

    def test_missing_supersedes_target_is_diagnosed(self):
        missing = make(id="DD-NEW", supersedesRef={"id": "DD-ABSENT", "revision": 1})
        result = dd.read_records([missing])
        self.assertEqual([(g["status"], g["id"]) for g in result["diagnostics"]], [("unresolved", "DD-NEW")])
        linked = dd.read_records([make(), make(id="DD-NEW", supersedesRef={"id": "DD-FIFO-FULL", "revision": 1})])
        self.assertEqual(linked["diagnostics"], [])

    def test_read_endpoint_checks_snapshot_and_resolves_project_records(self):
        from sael.server.api_read import View
        view = View.__new__(View)
        view.snapshot, view.key = 'snap', b'key'
        view.model = SimpleNamespace(profile='RTL', diagnostics=[], anchor_spans={'ANC-1': {}})
        view.records = {'REQ-FIFO-1': {'kind': 'Requirement', 'id': 'REQ-FIFO-1'},
                        'ANC-1': {'kind': 'Anchor', 'id': 'ANC-1'}}
        query = dict(profile='RTL', snapshot='snap', records=json.dumps([make()]))
        status, result = view.get('/api/v1/design-decisions', query)
        self.assertEqual(status, 200)
        self.assertEqual(result['data']['rows'][0]['unresolvedSourceAnchorRefs'], [])
        self.assertTrue(result['data']['candidateOnly'])
        self.assertEqual(view.get('/api/v1/design-decisions', dict(query, snapshot='old'))[0], 409)
        self.assertEqual(view.get('/api/v1/design-decisions', dict(query, records='{'))[0], 400)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'decisions.json'
            path.write_text(json.dumps(make()), encoding='utf8')
            view._source = lambda _: SimpleNamespace(path=path, lines=1, read=lambda *_: [path.read_text(encoding='utf8')])
            status, result = view.get('/api/v1/design-decisions', dict(profile='RTL', snapshot='snap', artifact='ART-DD'))
            self.assertEqual(status, 200)
            self.assertEqual(result['data']['artifactId'], 'ART-DD')
            self.assertEqual(result['data']['rows'][0]['decision'], 'Reject write')
            self.assertEqual(view.get('/api/v1/design-decisions', dict(query, artifact='ART-DD'))[0], 400)


if __name__ == "__main__":
    unittest.main()
