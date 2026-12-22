import json
from collections import OrderedDict
from pathlib import Path
import sys
from threading import Lock
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from combination_preview import _compile_preview, decision_page, related_links


class CombinationPreviewTest(unittest.TestCase):
    def test_shared_anchor_summary_is_bounded_and_reused(self):
        class CountedTraces(dict):
            reads = 0
            def get(self, *args):
                self.reads += 1
                return super().get(*args)

        owners = {'SPEC': [f'R{i}' for i in range(3000)]}
        traces = CountedTraces({owner: [dict(traceId='T')] for owner in owners['SPEC']})
        model = SimpleNamespace(preview_link_lock=Lock(), preview_link_index=(owners, traces, OrderedDict()))
        first = related_links(model, ['SPEC'])['SPEC']
        self.assertEqual((first['total'], len(first['items'])), (3000, 20))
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
