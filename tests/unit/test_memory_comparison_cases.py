"""Focused tests for the reviewed memory comparison input adapter."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from sael.source.memory_comparison_cases import case_digest, load_reviewed_memory_cases, project_memory_cases
from sael.core.memory_contract import comparison_payload


def case():
    return dict(id="CASE-1", memory=dict(depth=8, width=8, sourceAnchors=["ANC-1"],
                ports=[dict(id="R", kind="r", domainRef="CLK")]), pre={"3": 42},
                accesses=[dict(port="R", op="read", address=3)],
                observations=dict(rtl=dict(snapshot="S1", profile="P1", reads={"R": 42}, post={})))


class MemoryComparisonCasesTest(unittest.TestCase):
    def test_project_records_require_current_approved_review_and_resolved_source(self):
        value = case()
        target = dict(kind='Requirement', extensions=dict(memoryComparisonCase=value))
        model = SimpleNamespace(snapshot_id='S1', profile='P1', resolved={'ANC-1'}, stale=set(),
            anchor_spans={'ANC-1': {'startLine': 1}}, records={
                'CASE-1': target, 'ANC-1': dict(kind='Anchor', artifact='ART-1'), 'ART-1': dict(kind='Artifact')},
            reviews={'CASE-1': dict(decision='approved', targetDigest='current')}, target_digest=lambda _: 'current')
        self.assertEqual(project_memory_cases(model)[0]['pre'], {3: 42})
        model.reviews['CASE-1']['targetDigest'] = 'old'
        with self.assertRaisesRegex(ValueError, 'stale memory case review'):
            project_memory_cases(model)
        model.reviews['CASE-1']['targetDigest'] = 'current'
        model.stale.add('ART-1')
        with self.assertRaisesRegex(ValueError, 'Unresolved memory source anchor'):
            project_memory_cases(model)

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.value = case()
        self.file = self.root / "cases.json"
        self.file.write_text(json.dumps(dict(snapshot="S1", profile="P1", cases=[self.value])), encoding="utf-8")
        self.reviews = {"CASE-1": dict(decision="approved", snapshot="S1", profile="P1", digest=case_digest(self.value))}

    def load(self, **kw):
        args = dict(snapshot="S1", profile="P1", reviews=self.reviews, anchor_ids={"ANC-1"})
        args.update(kw)
        return load_reviewed_memory_cases(self.root, "cases.json", **args)

    def test_reviewed_case_feeds_existing_core(self):
        loaded = self.load()[0]
        self.assertEqual(loaded["pre"], {3: 42})
        p = comparison_payload(loaded["memory"], loaded["pre"], loaded["accesses"],
                               loaded["observations"], "S1", loaded["profile"])
        self.assertEqual(p["reads"][0]["value"], 42)
        self.assertEqual(p["rows"][0]["status"], "match")

    def test_stale_unreviewed_and_unresolved_inputs_are_rejected(self):
        for kw in (dict(snapshot="S2"), dict(profile="P2"), dict(reviews={}), dict(anchor_ids=set())):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.load(**kw)
        self.value["pre"]["3"] = 43
        self.file.write_text(json.dumps(dict(snapshot="S1", profile="P1", cases=[self.value])), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "stale memory case review"):
            self.load()

    def test_noncanonical_addresses_and_escape_are_rejected(self):
        self.value["pre"] = {"03": 42}
        self.reviews["CASE-1"]["digest"] = case_digest(self.value)
        self.file.write_text(json.dumps(dict(snapshot="S1", profile="P1", cases=[self.value])), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Address keys"):
            self.load()
        with self.assertRaises(ValueError):
            load_reviewed_memory_cases(self.root, "../cases.json", snapshot="S1", profile="P1",
                                       reviews=self.reviews, anchor_ids={"ANC-1"})

    def test_bank_policy_requires_reviewed_scope_and_resolved_anchor(self):
        self.value['memory'].update(bankCount=1)
        self.value['bankPolicy'] = dict(snapshotId='S1', profileId='P1', capacityPerBank=1,
                                        sourceAnchors=['BANK'])
        self.file.write_text(json.dumps(dict(snapshot='S1', profile='P1', cases=[self.value])), encoding='utf-8')
        self.reviews['CASE-1']['digest'] = case_digest(self.value)
        with self.assertRaisesRegex(ValueError, 'Unresolved bank policy anchor'):
            self.load()
        loaded = self.load(anchor_ids={'ANC-1', 'BANK'})[0]
        self.assertEqual(loaded['bankPolicy']['sourceAnchors'], ['BANK'])
        self.value['bankPolicy']['snapshotId'] = 'OLD'
        self.file.write_text(json.dumps(dict(snapshot='S1', profile='P1', cases=[self.value])), encoding='utf-8')
        self.reviews['CASE-1']['digest'] = case_digest(self.value)
        with self.assertRaisesRegex(ValueError, 'Bank policy scope mismatch'):
            self.load(anchor_ids={'ANC-1', 'BANK'})

    def test_lifecycle_requires_reviewed_scope_and_resolved_anchor(self):
        self.value['lifecycle'] = dict(snapshotId='S1', profileId='P1', event='reset',
            reset=dict(kind='constant', value=0), accessOrder='suppress', sourceAnchors=['RESET'])
        self.file.write_text(json.dumps(dict(snapshot='S1', profile='P1', cases=[self.value])), encoding='utf-8')
        self.reviews['CASE-1']['digest'] = case_digest(self.value)
        with self.assertRaisesRegex(ValueError, 'Unresolved lifecycle anchor'):
            self.load()
        self.assertEqual(self.load(anchor_ids={'ANC-1', 'RESET'})[0]['lifecycle']['event'], 'reset')


if __name__ == "__main__":
    unittest.main()
