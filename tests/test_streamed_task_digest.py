import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from task_router import ContextSlice, TaskRequest, TaskRouter, ProviderSpec


class StreamedTaskDigestTest(unittest.TestCase):
    def test_matches_canonical_json(self):
        slices = tuple(ContextSlice('RTL-1', f'R-{i}', i * 4, i * 4 + 4,
                                    'a' * 64, None if i % 2 else 1,
                                    None if i % 2 else 2) for i in range(1000))
        task = TaskRequest('TASK-1', 'propose_rtl_links', 'PROJECT', '日本語', 'default',
                           slices, preamble='仕様'.encode())
        payload = dict(taskId=task.task_id, kind=task.kind, projectId=task.project_id,
                       snapshotId=task.snapshot_id, profileId=task.profile_id,
                       sensitivity=task.sensitivity, externalAllowed=task.external_allowed,
                       preambleDigest=hashlib.sha256(task.preamble).hexdigest(),
                       slices=[dict(artifactId=s.artifact_id, rangeId=s.range_id,
                                    startByte=s.start_byte, endByte=s.end_byte,
                                    startLine=s.start_line, endLine=s.end_line, digest=s.digest)
                               for s in slices])
        expected = hashlib.sha256(json.dumps(payload, sort_keys=True,
                                              separators=(',', ':')).encode()).hexdigest()
        self.assertEqual(task.digest, expected)
        provider = ProviderSpec('ASTRA', 'model', frozenset({task.kind}), 100000,
                                frozenset({'internal'}), is_local=True)
        plan = TaskRouter().plan(task, [provider])
        assignment = plan.assignments[0]
        canonical = dict(preambleDigest=task.preamble_digest, ranges=payload['slices'])
        expected = hashlib.sha256(json.dumps(canonical, sort_keys=True,
                                             separators=(',', ':')).encode()).hexdigest()
        self.assertEqual(assignment.input_digest, expected)


if __name__ == '__main__':
    unittest.main()
