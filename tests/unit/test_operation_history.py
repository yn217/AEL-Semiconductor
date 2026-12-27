from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import operation_history as oh


def event(seq, prev, **extra):
    record = dict(eventId=f'E{seq}', streamId='S', sequence=seq, action='SPEC.edit', actorRef='a', actorKind='human',
                  identityAssurance='local_claim', targetRefs=['REQ-1'], baseSnapshotId='s0', resultSnapshotId='s1',
                  expectedRevision=seq, outcome='committed', occurredAt='2026-12-01T09:00:00+09:00',
                  recordedAt='2026-12-01T00:00:01Z', previousHash=prev, schemaVersion=1)
    record.update(extra)
    record['eventHash'] = oh.canonical_digest(record)
    return record


class OperationHistoryTest(unittest.TestCase):
    def test_invalid_stream_and_nonfinite_payload_do_not_break_chain_check(self):
        invalid = oh.normalize(dict(eventId="bad", streamId=[], sequence=1, eventHash="x"))
        nonfinite = oh.normalize(dict(eventId="nan", streamId="s", sequence=1,
                                          eventHash="x", value=float("nan")))
        result = oh.verify_chain([invalid, nonfinite])
        self.assertFalse(result["ok"])
        self.assertEqual([p["code"] for p in result["problems"]],
                         ["invalid_stream_or_sequence", "digest_mismatch"])

    def test_imported_identity_claim_cannot_authenticate_actor(self):
        view = oh.normalize(event(1, None, identityAssurance='authenticated'))
        self.assertEqual(view['actor']['assurance'], 'authenticated')
        self.assertEqual(view['actor']['label'], 'unverified_claim')
        self.assertIsNone(oh.normalize(event(True, None))['sequence'])

    def write(self, lines):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / 'h.jsonl'
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        return path

    def test_kinds_versions_targets_dates_distinct(self):
        view = oh.normalize(event(1, None))
        self.assertEqual(view['category'], 'SPEC')
        self.assertEqual(view['version']['baseSnapshotId'], 's0')
        self.assertEqual(view['targets'], ['REQ-1'])
        self.assertEqual(view['dates']['occurredAtUtc'], '2026-12-01T00:00:00+00:00')
        self.assertEqual(view['dates']['occurredOffset'], '+09:00')
        self.assertEqual(view['actor']['label'], 'unverified_claim')
        self.assertFalse(view['legacy'])

    def test_unknown_action_legacy_and_unknown_actor_preserved(self):
        legacy = {'eventId': 'L', 'action': 'frobnicate', 'extra': {'x': 1}}
        path = self.write([json.dumps(legacy), 'not json', '[1]'])
        result = oh.load(path)
        view = result['events'][0]
        self.assertEqual(view['category'], 'UNKNOWN')
        self.assertEqual(view['raw'], legacy)
        self.assertTrue(view['legacy'])
        self.assertEqual(view['actor']['kind'], 'unknown')
        self.assertIn('unknown_action', view['notes'])
        self.assertEqual([d['code'] for d in result['diagnostics']], ['invalid_json', 'not_an_object'])
        self.assertEqual(path.read_text(encoding='utf-8').count('\n'), 3)

    def test_non_committed_not_replay_input(self):
        self.assertFalse(oh.normalize(event(1, None, outcome='failed'))['replayInput'])

    def test_chain_ok_and_tamper_detected(self):
        first = event(1, None)
        second = event(2, first['eventHash'])
        views = [oh.normalize(first), oh.normalize(second)]
        self.assertTrue(oh.verify_chain(views)['ok'])
        bad = dict(second, reason='edited')
        codes = {p['code'] for p in oh.verify_chain([oh.normalize(first), oh.normalize(bad)])['problems']}
        self.assertEqual(codes, {'digest_mismatch'})
        gap = event(3, 'sha256:wrong')
        codes = {p['code'] for p in oh.verify_chain([oh.normalize(first), oh.normalize(gap)])['problems']}
        self.assertEqual(codes, {'sequence_gap', 'previous_hash_mismatch'})

    def test_bad_date_noted_and_render(self):
        view = oh.normalize(event(1, None, occurredAt='yesterday'))
        self.assertIn('bad_occurredAt', view['notes'])
        self.assertIn('human/unverified_claim', oh.render([view]))


if __name__ == '__main__':
    unittest.main()
