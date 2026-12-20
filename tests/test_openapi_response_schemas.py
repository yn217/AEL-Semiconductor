"""#115 ratchet: every documented operation needs a real 200 JSON response schema.

Operations listed in UNSCHEMATIZED are known gaps (their response shape cannot be checked yet). The list may
only shrink: adding a new operation without a schema, or giving a listed one a schema without removing it
here, fails. Do not add entries to make this pass; write the schema."""
import json
import unittest
from pathlib import Path

API = json.loads((Path(__file__).resolve().parents[1] / 'api' / 'openapi.json').read_text(encoding='utf8'))

UNSCHEMATIZED = {
    'GET /api/browse/{snapshot}/anchor-page',
    'GET /api/browse/{snapshot}/anchor/{anchor}',
    'GET /api/browse/{snapshot}/impact-anchor/{requirement}',
    'GET /api/browse/{snapshot}/impact-ranges/{requirement}',
    'GET /api/browse/{snapshot}/impact-reasons/{requirement}',
    'GET /api/browse/{snapshot}/impact/{requirement}',
    'GET /api/browse/{snapshot}/source-map',
    'GET /api/browse/{snapshot}/verification-ranges/{requirement}',
    'GET /api/browse/{snapshot}/verification/{requirement}',
    'GET /api/v1/diagram/{snapshotId}/{artifactId}',
    'GET /api/v1/eda-diagnostics/{snapshotId}',
    'GET /api/v1/eda/{snapshotId}',
    'GET /api/v1/global-source-search',
    'GET /api/v1/index/jobs/{jobId}',
    'GET /api/v1/markdown-context',
    'GET /api/v1/pattern-diff',
    'GET /api/v1/rtl-candidates',
    'GET /api/v1/rtl-structure-diff',
    'GET /api/v1/sdc/{snapshotId}/{artifactId}',
    'GET /api/v1/source-columns',
    'GET /api/v1/source-preview',
    'GET /api/v1/source-search',
    'GET /api/v1/spec-section-diff',
    'GET /api/v1/sv-context',
    'GET /api/v1/sva/{snapshotId}/{artifactId}',
    'GET /api/v1/tasks/rtl/plan-jobs/{jobId}',
    'GET /api/v1/tasks/rtl/plans/{taskId}',
    'GET /api/v1/uvm/{snapshotId}/{artifactId}',
    'GET /api/v1/waveform/{snapshotId}/{artifactId}',
    'POST /api/v1/ai-answer-preview',
    'POST /api/v1/ai-question-preview',
    'POST /api/v1/index/cancel',
    'POST /api/v1/manual-requirements',
    'POST /api/v1/matrix/cancel',
    'POST /api/v1/review-export',
    'POST /api/v1/source-search/cancel',
    'POST /api/v1/spec-import',
    'POST /api/v1/tasks/checkpoints/execute',
    'POST /api/v1/tasks/checkpoints/save',
    'POST /api/v1/tasks/impacts/execute',
    'POST /api/v1/tasks/patterns/execute',
    'POST /api/v1/tasks/patterns/save',
    'POST /api/v1/tasks/requirements/execute',
    'POST /api/v1/tasks/requirements/save',
    'POST /api/v1/tasks/reviews/execute',
    'POST /api/v1/tasks/rtl/execute',
    'POST /api/v1/tasks/rtl/jobs/{jobId}/cancel',
    'POST /api/v1/tasks/rtl/jobs/{jobId}/resume',
    'POST /api/v1/tasks/rtl/plan-jobs',
    'POST /api/v1/tasks/rtl/plan-jobs/{jobId}/cancel',
    'POST /api/v1/waveform/cancel',
}


def schemaless():
    found = set()
    for path, methods in API['paths'].items():
        for method, operation in methods.items():
            if method not in ('get', 'post'):
                continue
            ok = operation['responses'].get('200', {}).get('content', {}).get('application/json', {}).get('schema')
            if not ok or ok == {'type': 'object'}:
                found.add(f'{method.upper()} {path}')
    return found


class ResponseSchemaRatchet(unittest.TestCase):
    def test_no_new_operation_without_a_response_schema(self):
        self.assertEqual(sorted(schemaless() - UNSCHEMATIZED), [])

    def test_listed_operations_are_removed_once_they_have_a_schema(self):
        self.assertEqual(sorted(UNSCHEMATIZED - schemaless()), [])

    def test_listed_operations_exist(self):
        existing = {f'{m.upper()} {p}' for p, ms in API['paths'].items() for m in ms}
        self.assertEqual(sorted(UNSCHEMATIZED - existing), [])


if __name__ == '__main__':
    unittest.main()
