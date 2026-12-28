import json
from pathlib import Path
import tempfile
import unittest
from jsonschema import Draft202012Validator

from sael.source.source_coverage_ledger import document_summaries, filter_items
from sael.core.source_coverage_store import SourceCoverageStore, workbench_page
from test_source_coverage_ledger import entry, scope, unit


def fixture():
    docs = [dict(sourceId='SRC', registration='REGISTERED', expectedUnitCount=1),
            dict(sourceId='OTHER', registration='REGISTERED', expectedUnitCount=1)]
    units = [unit('P1'), dict(unit('P2', decomposition='PARTIAL'), sourceId='OTHER')]
    entries = [entry('E1', review='APPROVED'), dict(entry('E2', 'P2', state='PENDING'), sourceId='OTHER')]
    return scope(units, entries, docs=docs)


class SourceDocumentCoverageTests(unittest.TestCase):
    def test_local_denominators_and_filtered_residuals(self):
        data = fixture()
        docs = document_summaries(data)['items']
        by_id = {d['sourceId']: d for d in docs}
        self.assertEqual((by_id['SRC']['denominatorState'], by_id['SRC']['denominator'],
                          by_id['SRC']['processed'], by_id['SRC']['approved']), ('FIXED', 1, 1, 1))
        self.assertEqual((by_id['OTHER']['denominatorState'], by_id['OTHER']['denominator'],
                          by_id['OTHER']['unprocessed']), ('PROVISIONAL', None, 1))
        page = filter_items(data, None, source_id='OTHER')
        self.assertEqual({i['ref'] for i in page['page']}, {'P2', 'E2'})
        self.assertEqual(page['overall']['denominator'], 2)
        self.assertEqual(document_summaries(data, limit=1)['nextOffset'], 1)

    def test_completed_extraction_without_review_remains_actionable(self):
        data = fixture()
        data['entries'][0]['reviewState'] = 'PENDING'
        pending = filter_items(data, None, source_id='SRC', include_review=True)['page']
        self.assertEqual([(r['ref'], r['category']) for r in pending], [('E1', 'REVIEW_PENDING')])
        summary = document_summaries(data, source_id='SRC')['items'][0]
        self.assertEqual((summary['processed'], summary['approved']), (1, 0))

    def test_store_preserves_global_summary_and_rejects_foreign_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, '.sael', 'coverage', 'source.sqlite3')
            path.parent.mkdir(parents=True)
            store = SourceCoverageStore(path)
            store.save_scope(fixture(), 'reviewer', 'fixture')
            store.close()
            all_rows = workbench_page(tmp, 'S', 'p', 'COV')
            selected = workbench_page(tmp, 'S', 'p', 'COV', source_id='OTHER', document_offset=1, limit=1)
            self.assertEqual(selected['summary'], all_rows['summary'])
            self.assertEqual(selected['selectedDocument']['sourceId'], 'OTHER')
            self.assertEqual(selected['filteredCount'], 2)
            with self.assertRaises(KeyError):
                workbench_page(tmp, 'S', 'p', 'COV', source_id='FOREIGN')

    def test_openapi_documents_independent_document_cursor_and_filter(self):
        root = Path(__file__).resolve().parents[2]
        api = json.loads((root / 'contracts/api/openapi.json').read_text(encoding='utf8'))
        params = {p['name']: p for p in api['paths']['/api/v1/source-coverage']['get']['parameters']}
        for param in params.values():
            Draft202012Validator.check_schema(param['schema'])
        response = api['paths']['/api/v1/source-coverage']['get']['responses']['200']['content']['application/json']['schema']
        Draft202012Validator.check_schema(response)
        self.assertEqual(params['documentOffset']['schema']['minimum'], 0)
        self.assertEqual(params['source']['schema']['maxLength'], 256)


if __name__ == '__main__':
    unittest.main()
