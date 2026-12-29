"""EXT-103 candidate: spec change (add/remove/modify) yields impacted requirement/link IDs only."""
import sys, unittest
from pathlib import Path
from types import SimpleNamespace
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import change_impact


def snap(sid, records, profile="P"):
    return SimpleNamespace(root="R", project_id="R", profile=profile, snapshot_id=sid, records=records,
                           record_digests={k: repr(sorted(v.items(), key=str)) for k, v in records.items()},
                           sources={}, resolved=set(), runs={})


def req(i, text, anchors=()):
    return {"kind": "Requirement", "id": i, "statement": text, "sourceAnchors": list(anchors)}


def trace(i, src, dst):
    return {"kind": "Trace", "id": i, "from": {"id": src}, "to": {"id": dst}, "anchors": []}


def base():
    return {"REQ-A": req("REQ-A", "a"), "REQ-B": req("REQ-B", "b"),
            "TR-A": trace("TR-A", "REQ-A", "REQ-A"), "TR-B": trace("TR-B", "REQ-B", "REQ-B")}


def ids(rows):
    return {r["id"] for r in rows}


class SpecDeltaImpact(unittest.TestCase):
    def test_changed_spec_anchor_reaches_its_requirement_and_links_only(self):
        def model(sid, text_hash):
            records = base()
            records.update({
                'ART-S': dict(kind='Artifact', id='ART-S', artifactKind='spec'),
                'AN-A': dict(kind='Anchor', id='AN-A', artifact='ART-S',
                             locator=dict(type='range', textHash=text_hash)),
                'AN-B': dict(kind='Anchor', id='AN-B', artifact='ART-S',
                             locator=dict(type='range', textHash='same')),
                'REQ-A': req('REQ-A', 'a', ['AN-A']),
                'REQ-B': req('REQ-B', 'b', ['AN-B']),
                'TR-IN': trace('TR-IN', 'OTHER', 'REQ-A'),
                'OTHER': dict(kind='VerificationPattern', id='OTHER', requirements=[]),
            })
            snapshot = snap(sid, records)
            snapshot.sources = {'ART-S': SimpleNamespace(hash=sid)}
            snapshot.resolved = set(records)
            return snapshot
        old, new = model('S1', 'old'), model('S2', 'new')
        rows = {row['id']: row for row in change_impact.compare(old, new)}
        self.assertTrue({'REQ-A', 'TR-A', 'TR-IN'} <= set(rows))
        self.assertNotIn('REQ-B', rows)
        self.assertNotIn('TR-B', rows)
        self.assertEqual(rows['TR-IN']['reason'], 'incoming_trace')
        self.assertEqual(rows['TR-IN']['edgeVersions'], ['before', 'after'])

    def test_modified_requirement_flags_only_its_links(self):
        cur = base(); cur["REQ-A"] = req("REQ-A", "a2")
        rows = change_impact.compare(snap("S1", base()), snap("S2", cur))
        self.assertEqual(ids(rows), {"REQ-A", "TR-A"})
        self.assertEqual(next(r for r in rows if r["id"] == "REQ-A")["change"], "record_changed")

    def test_added_requirement_and_link(self):
        cur = base(); cur["REQ-C"] = req("REQ-C", "c"); cur["TR-C"] = trace("TR-C", "REQ-C", "REQ-A")
        rows = change_impact.compare(snap("S1", base()), snap("S2", cur))
        self.assertEqual({r["id"]: r["change"] for r in rows if r["change"] != "review_candidate"},
                         {"REQ-C": "added", "TR-C": "added"})
        self.assertNotIn("TR-B", ids(rows)); self.assertNotIn("REQ-B", ids(rows))

    def test_removed_requirement_still_reports_former_links(self):
        cur = base(); del cur["REQ-A"]; del cur["TR-A"]
        rows = change_impact.compare(snap("S1", base()), snap("S2", cur))
        self.assertEqual(ids(rows), {"REQ-A", "TR-A"})
        self.assertTrue(all(not r["present"] for r in rows))

    def test_removed_link_keeps_its_old_requirement_context_without_mutation(self):
        import copy
        old = base()
        current = base()
        del current['TR-A']
        before = copy.deepcopy((old, current))
        rows = change_impact.compare(snap('S1', old), snap('S2', current))
        self.assertIn('TR-A', ids(rows))
        self.assertNotIn('TR-B', ids(rows))
        self.assertEqual((old, current), before)

    def test_retargeted_link_reviews_both_endpoints_without_sibling_links(self):
        import copy
        old = base()
        old['REQ-C'] = req('REQ-C', 'c')
        old['TR-A2'] = trace('TR-A2', 'REQ-A', 'REQ-A')
        current = copy.deepcopy(old)
        current['TR-A'] = trace('TR-A', 'REQ-C', 'REQ-C')
        original = copy.deepcopy((old, current))
        rows = {r['id']: r for r in change_impact.compare(snap('S1', old), snap('S2', current))}
        self.assertEqual(set(rows), {'TR-A', 'REQ-A', 'REQ-C'})
        self.assertEqual(rows['TR-A']['change'], 'record_changed')
        self.assertEqual(rows['REQ-A']['edgeVersions'], ['before'])
        self.assertEqual(rows['REQ-C']['edgeVersions'], ['after'])
        self.assertEqual((old, current), original)

    def test_removed_link_does_not_expand_other_links_of_its_owner(self):
        old = base()
        old['TR-A2'] = trace('TR-A2', 'REQ-A', 'REQ-B')
        current = dict(old)
        del current['TR-A']
        rows = change_impact.compare(snap('S1', old), snap('S2', current))
        self.assertEqual(ids(rows), {'TR-A', 'REQ-A'})
        report = change_impact.eco_report(snap('S1', old), snap('S2', current))
        self.assertEqual(report['approval'], 'not_applied')
        self.assertEqual(report['unaffectedClaim'], 'not_established')

    def test_changed_link_does_not_report_unrelated_links_sharing_an_endpoint(self):
        old = base()
        old['TR-A2'] = trace('TR-A2', 'REQ-A', 'REQ-B')
        current = dict(old)
        current['TR-A'] = dict(old['TR-A'], note='reworded')
        rows = change_impact.compare(snap('S1', old), snap('S2', current))
        self.assertEqual(ids(rows), {'TR-A', 'REQ-A'})

    def test_changed_requirement_reports_endpoints_as_candidates_not_changes(self):
        old = base()
        old['TR-A2'] = trace('TR-A2', 'REQ-A', 'REQ-B')
        current = dict(old)
        current['REQ-A'] = req('REQ-A', 'a2')
        rows = {r['id']: r for r in change_impact.compare(snap('S1', old), snap('S2', current))}
        self.assertEqual(set(rows), {'REQ-A', 'TR-A', 'TR-A2', 'REQ-B'})
        self.assertNotIn('TR-B', rows)
        self.assertEqual(rows['REQ-B']['change'], 'review_candidate')
        self.assertEqual(rows['TR-A2']['change'], 'review_candidate')

    def test_unrelated_edit_in_shared_spec_file_does_not_fan_out_to_other_requirements(self):
        def spec_model(sid, text_hash, resolved):
            recs = {'ART-S': {'kind': 'Artifact', 'id': 'ART-S', 'artifactKind': 'spec'},
                    'AN1': {'kind': 'Anchor', 'id': 'AN1', 'artifact': 'ART-S', 'locator': {'type': 'range', 'textHash': 'x'}},
                    'AN2': {'kind': 'Anchor', 'id': 'AN2', 'artifact': 'ART-S', 'locator': {'type': 'range', 'textHash': 'y'}},
                    'REQ-A': {'kind': 'Requirement', 'id': 'REQ-A', 'sourceAnchors': ['AN1']},
                    'REQ-B': {'kind': 'Requirement', 'id': 'REQ-B', 'sourceAnchors': ['AN2']}}
            m = snap(sid, recs)
            m.sources = {'ART-S': SimpleNamespace(hash=text_hash)}
            m.resolved = set(resolved)
            return m
        rows = {r['id']: r for r in change_impact.compare(
            spec_model('S1', 'h1', {'AN1', 'AN2', 'ART-S'}), spec_model('S2', 'h2', set()))}
        self.assertEqual(set(rows), {'ART-S', 'AN1', 'AN2'})
        self.assertEqual({rows['AN1']['certainty'], rows['AN2']['certainty']}, {'undetermined'})
        self.assertNotIn('REQ-B', rows)

    def test_unchanged_anchor_in_edited_spec_file_stays_terminal(self):
        def spec_model(sid, text_hash):
            recs = {'ART-S': {'kind': 'Artifact', 'id': 'ART-S', 'artifactKind': 'spec'},
                    'AN1': {'kind': 'Anchor', 'id': 'AN1', 'artifact': 'ART-S', 'locator': {'type': 'range', 'textHash': 'x'}},
                    'REQ-A': {'kind': 'Requirement', 'id': 'REQ-A', 'sourceAnchors': ['AN1']}}
            m = snap(sid, recs)
            m.sources = {'ART-S': SimpleNamespace(hash=text_hash)}
            m.resolved = {'AN1', 'ART-S'}
            return m
        rows = change_impact.compare(spec_model('S1', 'h1'), spec_model('S2', 'h2'))
        self.assertEqual(ids(rows), {'ART-S', 'AN1'})
        self.assertEqual(next(r for r in rows if r['id'] == 'AN1')['anchorTextState'], 'unchanged')

    def test_no_change_returns_nothing(self):
        self.assertEqual(change_impact.compare(snap("S1", base()), snap("S2", base())), [])

    def test_invalid_snapshot_pairs_rejected(self):
        with self.assertRaises(ValueError):
            change_impact.compare(snap("S1", base()), snap("S1", base()))
        with self.assertRaises(ValueError):
            change_impact.compare(snap("S1", base()), snap("S2", base(), profile="Q"))


if __name__ == "__main__": unittest.main()
