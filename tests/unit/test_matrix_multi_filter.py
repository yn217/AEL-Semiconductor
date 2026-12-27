import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import sys as _trace_sys
from pathlib import Path as _TracePath
_trace_sys.path.insert(0, str(_TracePath(__file__).resolve().parents[1]))
from integration import test_matrix_mixed_states_http as mixed


class MatrixMultiFilterTest(unittest.TestCase):
    def test_any_all_search_and_counts_on_mixed_project(self):
        with TemporaryDirectory() as directory:
            model = mixed.model_loader.load(mixed.build(directory))
            with mixed.matrix_server(model) as get:
                def all_rows(**query):
                    rows, start = [], 0
                    while True:
                        page = get('matrix', start=start, size=20, **query)
                        rows.extend(page['items'])
                        start += len(page['items'])
                        if start >= page['total']:
                            return rows
                def identity(row):
                    return (row['req']['id'], row['ac']['id'], row['ob']['id'] if row['ob'] else None)
                all_items = all_rows()
                flags = ('パターン未リンク', '未実施', 'FAIL 記録', '証跡不足', '対象外・承認済み')
                for selected in ((flags[0], flags[1]), (flags[0], flags[2]), (flags[3], flags[4])):
                    for match in ('all', 'any'):
                        expected = {identity(row) for row in all_items if
                            (all(f in row['flags'] for f in selected) if match == 'all'
                             else any(f in row['flags'] for f in selected))}
                        rows = all_rows(flags='|'.join(selected), match=match)
                        self.assertEqual({identity(row) for row in rows}, expected, (selected, match))
                narrowed = all_rows(flags='|'.join(('パターン候補のみ', 'FAIL 記録')), match='all', term=mixed.FAIL_OB.lower())
                self.assertEqual({row['ob']['id'] for row in narrowed}, {mixed.FAIL_OB})
                summary = get('matrix-coverage')['summary']
                get('matrix', flags='|'.join(flags), match='any')
                self.assertEqual(get('matrix-coverage')['summary'], summary)
                with self.assertRaises(HTTPError) as error:
                    get('matrix', flags=flags[0], match='invalid')
                self.assertEqual(error.exception.code, 400)


if __name__ == '__main__':
    unittest.main()
