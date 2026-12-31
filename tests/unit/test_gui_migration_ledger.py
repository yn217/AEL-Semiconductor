from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import gui_migration_ledger as led

H = "a" * 64


def rec(i="L1", **kw):
    r = {"legacyId": i, "sourcePath": "viewer/app/app.js#x", "legacyBehavior": "select", "mappingKind": "1:1",
         "migrationStrategy": "adapter", "risk": "low", "owner": "dev", "status": "VERIFIED",
         "evidenceDigest": H, "targetSpecId": "GUI-005", "targetComponentId": "C1", "testIds": ["MG-T26"]}
    r.update(kw)
    return r


class LedgerTest(unittest.TestCase):
    def test_switch_preview_orders_rollback_and_preserves_drafts(self):
        from datetime import datetime, timezone
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        a = dict(workId='A', dependencyIds=[], audience='pilot', schemaCompatibility='v1',
                 expiresAt='2027-01-01T00:00:00Z', evidenceDigest=H)
        a.update(dict.fromkeys(('sharedCanonicalStore', 'sharedCAS', 'sharedIdempotency', 'draftPreserved',
                                'selectionPreserved', 'permissionsRechecked', 'snapshotBound'), True))
        b = dict(a, workId='B', dependencyIds=['A'])
        ws = dict(projectId='P', snapshotId='S', profileId='F', dirty=True, draftDigest=H)
        plan = led.preview_flag_transition([b, a], [], ['B', 'A'], 'pilot', ws, now)
        self.assertEqual((plan['status'], plan['enable']), ('REQUIRES_EVIDENCE_REVIEW', ['A', 'B']))
        self.assertEqual(led.preview_flag_transition([a, b], ['A', 'B'], [], 'pilot', ws, now)['disable'], ['B', 'A'])
        self.assertEqual(led.preview_flag_transition([a, b], [], ['B'], 'pilot', ws, now)['status'], 'BLOCKED')
        self.assertEqual(led.preview_flag_transition([a, b], [], ['A'], 'other', ws, now)['status'], 'BLOCKED')
        self.assertEqual(led.preview_flag_transition([a], [], ['A'], 'pilot', dict(ws, draftDigest=None), now)['status'], 'BLOCKED')
        blocked = led.preview_flag_transition([a, b], [], ['A'], 'other', ws, now)
        self.assertEqual((blocked['enable'], blocked['disable']), ([], []))
        self.assertNotIn('previewDigest', blocked)
        changed = led.preview_flag_transition([b, a], [], ['A', 'B'], 'pilot', dict(ws, draftDigest='b'*64), now)
        self.assertNotEqual(plan['previewDigest'], changed['previewDigest'])
        same = led.preview_flag_transition([a, b], [], ['A', 'B'], 'pilot', ws, now)
        self.assertEqual(plan['previewDigest'], same['previewDigest'])

    def test_rollout_dependency_order_and_cycles(self):
        from datetime import datetime, timezone
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        flag = dict(workId='A', dependencyIds=[], audience='pilot', schemaCompatibility='v1',
                    expiresAt='2027-01-01T00:00:00Z', evidenceDigest=H)
        flag.update(dict.fromkeys(('sharedCanonicalStore', 'sharedCAS', 'sharedIdempotency', 'draftPreserved',
                                   'selectionPreserved', 'permissionsRechecked', 'snapshotBound'), True))
        second = dict(flag, workId='B', dependencyIds=['A'])
        self.assertEqual(led.evaluate_flag_rollout([second, flag], now)['order'], ['A', 'B'])
        self.assertEqual(led.evaluate_flag_rollout([dict(flag, dependencyIds=['B']), second], now)['status'], 'BLOCKED')
        self.assertEqual(led.evaluate_flag_rollout([dict(flag, dependencyIds=['missing'])], now)['status'], 'BLOCKED')
        self.assertEqual(led.evaluate_flag_rollout([], now)['status'], 'BLOCKED')
        self.assertEqual(led.evaluate_flag_rollout([], now, 'No switches used')['status'], 'REQUIRES_EVIDENCE_REVIEW')

    def test_preview_quarantines_lost_evidence_without_defaults(self):
        source = dict(id='R1', sourceDigest=H, references=['R2'], approvalHistory=['A1'],
                      evidence=['E1'], expectedSet=['X1'], draft='keep')
        self.assertEqual(led.evaluate_data_preview([source], [dict(source)])['status'], 'REQUIRES_EVIDENCE_REVIEW')
        changed = dict(source, expectedSet=[])
        del changed['draft']
        result = led.evaluate_data_preview([source], [changed])
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertIn('expectedSet not preserved', result['quarantine']['R1'])
        self.assertIn('draft unknown field lost', result['quarantine']['R1'])
        self.assertEqual(source['expectedSet'], ['X1'])

    def test_flag_switch_requires_preserved_state_and_unexpired_scope(self):
        from datetime import datetime, timezone
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        flag = dict(workId='MG01', dependencyIds=[], audience='pilot', schemaCompatibility='v1',
                    expiresAt='2027-01-01T00:00:00Z', evidenceDigest=H)
        for key in ('sharedCanonicalStore', 'sharedCAS', 'sharedIdempotency', 'draftPreserved',
                    'selectionPreserved', 'permissionsRechecked', 'snapshotBound'):
            flag[key] = True
        self.assertEqual(led.evaluate_flag_contract(flag, now)['status'], 'REQUIRES_EVIDENCE_REVIEW')
        self.assertEqual(led.evaluate_flag_contract(dict(flag, draftPreserved=False), now)['status'], 'BLOCKED')
        self.assertEqual(led.evaluate_flag_contract(dict(flag, expiresAt='2025-01-01T00:00:00Z'), now)['status'], 'BLOCKED')

    def test_many_to_many_mapping_groups(self):
        records = [rec('L1', mappingKind='N:M', targetComponentId='T1'),
                   rec('L2', mappingKind='N:M', targetComponentIds=['T1', 'T2'])]
        self.assertTrue(led.validate_mapping_groups(records, [dict(legacyIds=['L1', 'L2'], targetIds=['T1', 'T2'])]))
        with self.assertRaisesRegex(ValueError, 'inconsistent'):
            led.validate_mapping_groups(records, [dict(legacyIds=['L1', 'L2'], targetIds=['T1'])])
        with self.assertRaisesRegex(ValueError, 'missing'):
            led.validate_mapping_groups(records, [])
        with self.assertRaisesRegex(ValueError, 'target components'):
            led.validate_mapping_groups(records, [dict(legacyIds=['L1', 'L2'], targetIds=['T1', 'wrong'])])

    def test_compare_inventory_keeps_unapproved_removals_blocked(self):
        before = dict(controls=[dict(legacyId="L1", tag="button", label="old"),
                                dict(legacyId="L2", tag="button"), dict(legacyId="L3", tag="input")])
        after = dict(controls=[dict(legacyId="L1", tag="button", label="new")])
        result = led.compare_inventories(before, after, [rec("L1"), rec("L2")])
        self.assertEqual(result["removalBlockers"], ["L2", "L3"])
        self.assertEqual(result["changed"], ["L1"])
        self.assertEqual(result["unmapped"], ["L3"])
        self.assertEqual(result["dynamicBehavior"], "UNKNOWN")

    def bad(self, r):
        with self.assertRaises(ValueError):
            led.validate_record(r)

    def test_valid(self):
        led.validate_record(rec())

    def test_missing_field_and_enums(self):
        r = rec(); del r["owner"]; self.bad(r)
        self.bad(rec(status="DONE"))
        self.bad(rec(mappingKind="2:2"))

    def test_unknown_cannot_be_mapped(self):
        self.bad(rec(mappingKind="UNKNOWN", status="MAPPED"))
        led.validate_record(rec(mappingKind="UNKNOWN", status="UNRESOLVED"))

    def test_verified_needs_tests_and_targets(self):
        self.bad(rec(testIds=[]))
        self.bad(rec(targetComponentId=""))
        self.bad(rec(evidenceDigest="unverified"))

    def test_deprecation_needs_independent_approval(self):
        dep = {f: "x" for f in led.DEPRECATION_FIELDS}
        dep["approval"] = dict(reviewerId="dev", reviewerType="human", provenance="human_approval",
                               result="approved", legacyId="L1", evidenceDigest=H)
        self.bad(rec(status="DEPRECATED", deprecation=dep))
        dep["approval"]["reviewerId"] = "lead"
        led.validate_record(rec(status="DEPRECATED", deprecation=dep))
        self.bad(rec("L2", status="DEPRECATED", deprecation=dep))
        self.bad(rec(status="REMOVED"))

    def test_duplicate_ids(self):
        with self.assertRaises(ValueError):
            led.validate_ledger([rec("A"), rec("A")])

    def test_summary_sets(self):
        dep = {f: "x" for f in led.DEPRECATION_FIELDS}
        dep["approval"] = dict(reviewerId="lead", reviewerType="human", provenance="human_approval",
                               result="approved", legacyId="C", evidenceDigest=H)
        rs = [rec("A"), rec("B", status="MAPPED", testIds=[]),
              rec("C", status="DEPRECATED", deprecation=dep),
              rec("D", mappingKind="UNKNOWN", status="INVENTORIED")]
        s = led.summarize(rs, legacy_universe=["A", "B", "C", "D", "E"])
        self.assertEqual(s["unmapped"], ["D", "E"])
        self.assertEqual(s["unverified"], ["B", "C", "D", "E"])
        self.assertEqual(s["unlisted"], ["E"])
        self.assertEqual(s["unknown"], ["D"])
        self.assertFalse(s["complete"])

    def test_complete(self):
        self.assertFalse(led.summarize([rec("A")])["complete"])
        self.assertTrue(led.summarize([rec("A")], legacy_universe=["A"])["complete"])
        self.assertFalse(led.summarize([])["complete"])

    def test_new_and_legacy_only_do_not_close_legacy_obligations(self):
        result = led.summarize([rec("A"), rec("N", mappingKind="NEW"),
                                rec("L", mappingKind="LEGACY_ONLY")], ["A", "L"])
        self.assertEqual(result["L"], ["A", "L"])
        self.assertEqual(result["unmapped"], ["L"])
        self.assertEqual(result["unverified"], ["L"])
        self.assertFalse(result["complete"])
        collision = led.summarize([rec("N", mappingKind="NEW")], ["N"])
        self.assertEqual(collision["unlisted"], ["N"])
        self.assertFalse(collision["complete"])

    def test_behavior_inventory_must_cover_the_baseline_universe(self):
        inventory = [dict(legacyId="A", behaviorDigest=H)]
        result = led.compare_behavior_contracts(inventory, inventory, [rec("A")], ["A", "B"])
        self.assertEqual(result["missingBaseline"], ["B"])
        self.assertFalse(result["complete"])
        removed = led.compare_behavior_contracts([dict(legacyId="A")], [], [rec("A")], ["A"])
        self.assertEqual(removed["unknown"], ["A"])
        with self.assertRaises(ValueError):
            led.compare_behavior_contracts(inventory, inventory, [rec("A")], ["A", "A"])


if __name__ == "__main__":
    unittest.main()
