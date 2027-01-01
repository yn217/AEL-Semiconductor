import json
from collections import OrderedDict
from pathlib import Path
import sys
from threading import Lock
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from combination_preview import _compile_preview, decision_page, related_links, related_patterns


class CombinationPreviewTest(unittest.TestCase):
    def test_execution_evidence_reuses_snapshot_index_and_pins_source_hash(self):
        from sael.combination.combination_preview import related_execution_evidence
        req = dict(id='REQ', kind='Requirement', lifecycle='draft', sourceAnchors=['SPEC'], applicability=dict(profiles=['p']))
        trace = dict(id='T', relation='verified_by', lifecycle='draft', scope=['p'],
                     **{'from': dict(id='REQ'), 'to': dict(id='VP', fieldId='CP')})
        run = dict(id='RUN', runId='RUN', profileId='p', lifecycle='draft', artifacts=['LOG'],
                   results=[dict(patternId='VP', checkpointId='CP', status='fail', artifactId='LOG', span={'startLine': 1})])
        model = SimpleNamespace(profile='p', by_kind={'Requirement': [req], 'Trace': [trace], 'EvidenceRun': [run]},
            valid_traces={'T'}, reviews={'T': dict(decision='approved')}, records={'VP': dict(kind='VerificationPattern')},
            runs={'RUN': 'current'}, sources={'LOG': SimpleNamespace(hash='hash')}, preview_link_lock=Lock())
        first = related_execution_evidence(model, ['SPEC'])
        self.assertEqual(first['SPEC'][0]['jump']['hash'], 'hash')
        self.assertEqual(first['SPEC'][0]['status'], 'fail')
        index = model.preview_execution_index
        self.assertEqual(related_execution_evidence(model, ['OTHER']), {})
        self.assertIs(model.preview_execution_index, index)

    def test_pattern_links_without_code_preserve_owner_checkpoint_and_review(self):
        req = dict(id='REQ', kind='Requirement', lifecycle='draft', sourceAnchors=['SPEC'],
                   applicability=dict(profiles=['default']))
        pattern = dict(id='VP', kind='VerificationPattern', lifecycle='draft', profileId='default')
        trace = dict(id='T', relation='verified_by', lifecycle='draft', scope=['default'],
                     **{'from': dict(id='REQ'), 'to': dict(id='VP', fieldId='CP')})
        model = SimpleNamespace(profile='default', by_kind={'Requirement': [req], 'Trace': [trace],
            'Review': []}, valid_traces={'T'}, reviews={'T': dict(decision='approved')},
            records={'VP': pattern}, preview_link_lock=Lock())
        links = related_patterns(model, ['SPEC', 'OTHER'])
        self.assertEqual(links, {'SPEC': [dict(requirementId='REQ', patternId='VP', traceId='T',
                                               reviewState='approved', checkpointId='CP')]})
        index = model.preview_pattern_index
        self.assertEqual(related_patterns(model, ['SPEC']), links)
        self.assertIs(model.preview_pattern_index, index)
        model.preview_pattern_index = None
        model.reviews = {}
        self.assertEqual(related_patterns(model, ['SPEC'])['SPEC'][0]['reviewState'], 'proposed')
        model.preview_pattern_index = None
        trace['scope'] = ['other']
        self.assertEqual(related_patterns(model, ['SPEC']), {})

    def test_shared_anchor_summary_lists_every_link_and_is_reused(self):
        class CountedTraces(dict):
            reads = 0
            def get(self, *args):
                self.reads += 1
                return super().get(*args)

        owners = {'SPEC': [f'R{i}' for i in range(3000)]}
        traces = CountedTraces({owner: [dict(traceId='T')] for owner in owners['SPEC']})
        model = SimpleNamespace(preview_link_lock=Lock(), preview_link_index=(owners, traces, OrderedDict()))
        first = related_links(model, ['SPEC'])['SPEC']
        self.assertEqual((first['total'], len(first['items'])), (3000, 3000))
        self.assertEqual({item['requirementId'] for item in first['items']}, set(owners['SPEC']))
        reads = traces.reads
        self.assertEqual(related_links(model, ['SPEC'])['SPEC'], first)
        self.assertEqual(traces.reads, reads)

    def test_shared_anchor_links_preserve_review_state_and_exclude_stale(self):
        req = dict(kind='Requirement', id='R', lifecycle='draft', sourceAnchors=['SPEC'],
                   applicability=dict(profiles=['default']))
        def trace(name):
            return dict(id=name, scope=['default'], lifecycle='draft', relation='implemented_by',
                        anchors=[dict(anchorId='RTL')], **{'from': dict(id='R')})
        model = SimpleNamespace(profile='default', by_kind={'Requirement': [req],
            'Trace': [trace('T1'), trace('T2'), trace('T3')],
            'Review': [dict(targetId='T1'), dict(targetId='T2')]},
            valid_traces={'T1', 'T2', 'T3'}, reviews={'T1': dict(decision='approved')},
            records={'RTL': dict(kind='Anchor', artifact='ART'), 'ART': dict(artifactKind='rtl')},
            resolved={'RTL'}, anchor_spans={'RTL': dict(startLine=3)},
            preview_link_lock=Lock(), preview_link_index=None)
        result = related_links(model, ['SPEC', 'OTHER'])
        self.assertEqual(result['OTHER']['total'], 0)
        self.assertEqual([x['reviewState'] for x in result['SPEC']['items']], ['approved', 'proposed'])
        self.assertEqual([x['traceId'] for x in result['SPEC']['items']], ['T1', 'T3'])

    def test_shared_anchor_links_distinguish_artifact_kinds_and_skip_non_targets(self):
        req = dict(kind='Requirement', id='R', lifecycle='draft', sourceAnchors=['SPEC'],
                   applicability=dict(profiles=['default']))
        kinds = dict(T1='rtl', T2='sva', T3='test', T4='log')
        relations = dict(T1='implemented_by', T2='verified_by', T3='verified_by', T4='verified_by')
        def trace(name):
            return dict(id=name, scope=['default'], lifecycle='draft', relation=relations[name],
                        anchors=[dict(anchorId='A' + name)], to=dict(id='X' + name), **{'from': dict(id='R')})
        records = {}
        for name, kind in kinds.items():
            records['A' + name] = dict(kind='Anchor', artifact='ART' + name)
            records['ART' + name] = dict(artifactKind=kind)
        model = SimpleNamespace(profile='default', by_kind={'Requirement': [req],
            'Trace': [trace(n) for n in kinds], 'Review': []},
            valid_traces=set(kinds), reviews={}, records=records,
            resolved={'A' + n for n in kinds}, anchor_spans={'A' + n: dict(startLine=1) for n in kinds},
            preview_link_lock=Lock(), preview_link_index=None)
        group = related_links(model, ['SPEC'])['SPEC']
        self.assertEqual(group['total'], 3)
        self.assertEqual([(x['traceId'], x['artifactKind'], x['relation'], x['reviewState'])
                          for x in group['items']],
                         [('T1', 'rtl', 'implemented_by', 'proposed'),
                          ('T2', 'sva', 'verified_by', 'proposed'),
                          ('T3', 'test', 'verified_by', 'proposed')])

    def test_content_cache_and_resolved_anchors_are_snapshot_local(self):
        table = dict(id="DT", title="Preview", profileId="default",
                     axes=[dict(id="a", partitions=[dict(id="0")])], outputs=[dict(id="out")],
                     rules=[dict(id="r", selector={"a": ["0"]}, priority=None,
                                 expectations={"out": dict(kind="undefined", sourceAnchorRefs=["A", "B"])})])
        _compile_preview.cache_clear()
        with TemporaryDirectory() as root:
            path = Path(root) / "analysis/decision-table-preview.json"
            path.parent.mkdir()
            path.write_text(json.dumps(table), encoding="utf8")
            model = SimpleNamespace(root=Path(root).resolve(), profile="default", snapshot_id="S1",
                                    records={"A": dict(kind="Anchor", artifact="DOC"),
                                             "B": dict(kind="Anchor", artifact="DOC")},
                                    resolved={"A"}, anchor_spans={"A": dict(startLine=1)}, by_kind={},
                                    valid_traces=set(), reviews={}, preview_link_lock=Lock(), preview_link_index=None)
            first = decision_page(model, 0, 20)
            with patch.object(Path, "open", side_effect=AssertionError("unexpected reread")):
                second = decision_page(model, 0, 20)
            self.assertEqual(first["anchors"], {"A": dict(artifact="DOC", span=dict(startLine=1))})
            self.assertEqual(first["rows"][0]["cells"][0]["specificationState"], "needs_review")
            self.assertEqual(first["previewDigest"], second["previewDigest"])
            self.assertEqual((first["snapshotId"], first["profileId"]), ("S1", "default"))
            self.assertEqual(_compile_preview.cache_info().hits, 1)
            table["title"] = "Changed"
            path.write_text(json.dumps(table), encoding="utf8")
            self.assertNotEqual(first["previewDigest"], decision_page(model)["previewDigest"])
            model.profile = "other"
            with self.assertRaises(ValueError):
                decision_page(model)


if __name__ == "__main__":
    unittest.main()
