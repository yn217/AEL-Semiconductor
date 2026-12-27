"""#115: cursor reuse across snapshots, and second pages of eda / eda-diagnostics over real HTTP.

Cursor: View keys are random per View, so the two Views below share one key on purpose; only the snapshot bound into
the cursor identity then differs. EDA pages: the in-memory model gets 230 synthetic constraints / diagnostics (the
fixture on disk is untouched), so the numbers prove paging, not real EDA tool output."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration import test_openapi_post_contract as contract
from api_read import View
from model_loader import load

API = contract.API


class CursorAcrossSnapshots(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        project = Path(cls.tmp.name) / 'sync_fifo'
        shutil.copytree(ROOT / 'examples' / 'sync_fifo', project)
        cls.old = load(project)
        spec = project / 'specs' / 'fifo.md'
        spec.write_text(spec.read_text(encoding='utf-8') + '\n', encoding='utf-8')
        cls.new = load(project)
        cls.old_view, cls.new_view = View(cls.old), View(cls.new)
        cls.new_view.key = cls.old_view.key

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def get(self, view, status, **params):
        params.setdefault('profile', view.model.profile)
        params.setdefault('snapshot', view.snapshot)
        code, result = view.get('/api/v1/patterns', params)
        self.assertEqual(code, status, result)
        validator = contract.response_validator('/api/v1/patterns', 'get', status)
        validator.validate(result)
        return result

    def test_the_two_snapshots_differ(self):
        self.assertNotEqual(self.old.snapshot_id, self.new.snapshot_id)

    def test_cursor_is_accepted_by_its_own_snapshot(self):
        cursor = self.get(self.old_view, 200, limit='1')['nextCursor']
        self.get(self.old_view, 200, limit='1', cursor=cursor)
        newer = self.get(self.new_view, 200, limit='1')['nextCursor']
        self.get(self.new_view, 200, limit='1', cursor=newer)

    def test_cursor_of_another_snapshot_is_rejected_even_with_the_same_key(self):
        cursor = self.get(self.old_view, 200, limit='1')['nextCursor']
        body = self.get(self.new_view, 400, limit='1', cursor=cursor)
        contract.ERROR.validate(body)

    def test_old_snapshot_name_on_the_new_view_is_a_retryable_409_before_the_cursor_is_read(self):
        cursor = self.get(self.old_view, 200, limit='1')['nextCursor']
        body = self.get(self.new_view, 409, limit='1', cursor=cursor, snapshot=self.old.snapshot_id)
        self.assertTrue(body['retryable'])
        self.assertEqual(body['code'], 'HTTP_409')


class SecondPages(contract.Base):
    COUNT = 230

    def requirement(self):
        return self.model.by_kind['Requirement'][0]

    def page(self, path, query=''):
        status, body = self.call('GET', path + query)
        self.assertEqual(status, 200, body)
        return body

    def test_eda_pages_chain_to_a_null_nextOffset(self):
        requirement = self.requirement()
        requirement['edaConstraints'] = [dict(metric=f'm{i:03d}', profiles=[self.model.profile]) for i in range(self.COUNT)]
        path = f'/api/v1/eda/{self.model.snapshot_id}'
        validator = contract.response_validator('/api/v1/eda/{snapshotId}', 'get', 200)
        seen, offset, pages = [], 0, 0
        while offset is not None:
            body = self.page(path, f'?requirement={requirement["id"]}&offset={offset}')
            validator.validate(body)
            seen += [row['constraint']['metric'] for row in body['items']]
            expected = offset + 100 if offset + 100 < self.COUNT else None
            self.assertEqual(body['nextOffset'], expected, body['nextOffset'])
            offset, pages = body['nextOffset'], pages + 1
        self.assertEqual((pages, seen), (3, [f'm{i:03d}' for i in range(self.COUNT)]))   # none lost, none repeated
        self.assertEqual(self.page(path, f'?requirement={requirement["id"]}&offset=230')['items'], [])

    def test_eda_diagnostic_pages_chain_and_filter_by_category(self):
        runs = [dict(id=f'RUN-{i}', runId=f'run-{i}', profileId=self.model.profile,
                     edaDiagnostics=[dict(category='cdc' if i % 2 else 'lint', message=f'd{i:03d}')]) for i in range(self.COUNT)]
        self.model.by_kind['EvidenceRun'] = runs
        path = f'/api/v1/eda-diagnostics/{self.model.snapshot_id}'
        validator = contract.response_validator('/api/v1/eda-diagnostics/{snapshotId}', 'get', 200)
        for category, total in ((None, self.COUNT), ('cdc', self.COUNT // 2), ('lint', self.COUNT // 2)):
            seen, offset = [], 0
            while offset is not None:
                query = f'?offset={offset}' + (f'&category={category}' if category else '')
                body = self.page(path, query)
                validator.validate(body)
                self.assertEqual(body['total'], total)
                seen += [row['message'] for row in body['items']]
                offset = body['nextOffset']
            self.assertEqual((len(seen), len(set(seen))), (total, total), category)

    def test_page_errors_carry_the_error_body(self):
        snapshot = self.model.snapshot_id
        self.expect_error(400, 'GET', f'/api/v1/eda/{snapshot}?offset=abc')
        self.expect_error(400, 'GET', f'/api/v1/eda/{snapshot}?offset=1&offset=2')
        self.expect_error(400, 'GET', f'/api/v1/eda-diagnostics/{snapshot}?category=nope')
        self.expect_error(409, 'GET', f'/api/v1/eda/{"f" * 64}')
        self.expect_error(409, 'GET', f'/api/v1/eda-diagnostics/{"f" * 64}')


if __name__ == '__main__':
    unittest.main()
