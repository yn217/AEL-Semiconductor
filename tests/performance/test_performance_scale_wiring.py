"""docs/96 8.3 rules checked against the real Core paths (source preview, exploration_plan, model_loader)."""
import shutil
import sys
import tracemalloc
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import exploration_plan as ep
import model_loader
import performance_scale as ps
import serve
import source_index
import source_preview


class RealTransferIsBounded(unittest.TestCase):
    def big_project(self, tmp):
        project = shutil.copytree(serve.PROJECT, Path(tmp) / 'project')
        target = project / 'rtl/sync_fifo.sv'
        target.write_bytes(target.read_bytes() + b'// filler line for scale\n' * 20000)
        return project, target

    def test_preview_never_returns_the_whole_file(self):
        with TemporaryDirectory() as tmp:
            project, target = self.big_project(tmp)
            first = source_preview.read_spec(project, None, 'rtl/sync_fifo.sv', 0, kind='rtl')
            self.assertGreater(target.stat().st_size, 400_000)
            self.assertLessEqual(len(first['text'].encode()), source_preview.WINDOW)
            self.assertIsNotNone(first['next'])
            self.assertLess(len(first['text'].encode()), target.stat().st_size)

    def test_preview_pages_cover_the_file_without_gap(self):
        with TemporaryDirectory() as tmp:
            project, target = self.big_project(tmp)
            parts, offset, version = [], 0, None
            while offset is not None:
                page = source_preview.read_spec(project, None, 'rtl/sync_fifo.sv', offset, version, kind='rtl')
                version = page['version']
                parts.append(page['text'])
                offset = page['next']
            self.assertEqual(''.join(parts).encode(), target.read_bytes())
            self.assertGreater(len(parts), 1)

    def test_preview_rejects_offset_beyond_file_and_stale_version(self):
        with TemporaryDirectory() as tmp:
            project, target = self.big_project(tmp)
            size = target.stat().st_size
            with self.assertRaises(Exception):
                source_preview.read_spec(project, None, 'rtl/sync_fifo.sv', size + 1, 'x', kind='rtl')
            with self.assertRaises(source_preview.Changed):
                source_preview.read_spec(project, None, 'rtl/sync_fifo.sv', 10, kind='rtl')

    def test_path_listing_page_stays_within_transfer_limit(self):
        page = source_preview.path_page(serve.PROJECT, kind='rtl', limit=200)
        self.assertLessEqual(len(page['items']), ps.MAX_PAGE_ITEMS)
        self.assertTrue(ps.check_transfer(dict(kind='list', limit=200))['allowed'])
        with self.assertRaises(ValueError):
            source_preview.path_page(serve.PROJECT, kind='rtl', limit=ps.MAX_PAGE_ITEMS)

    def test_source_range_fetch_is_capped(self):
        with TemporaryDirectory() as tmp:
            project, _ = self.big_project(tmp)
            model = model_loader.load(project, full=True)
            source = next(iter(model.sources.values()))
            with self.assertRaises(ValueError):
                source.range_text(1, 1, 20000, 1)

    def test_provisional_limits_are_not_reported_as_confirmed(self):
        info = ps.limit_basis()
        self.assertFalse(info['confirmed'])
        self.assertEqual(info['basis'], 'unspecified_provisional')
        self.assertEqual(info['maxPageItems'], ps.MAX_PAGE_ITEMS)


class MillionCandidatesOnRealEnumeration(unittest.TestCase):
    def test_ordered_pair_million_candidates_by_cursor_pages(self):
        operations = list(range(1000))
        total = ep.skeleton_count('ordered_pair', len(operations))
        self.assertEqual(total, 10 ** 6)
        plan = dict(id='STRESS', revision=1)
        cursor, seen, last, biggest = ep.new_cursor('STRESS', 1), 0, None, 0
        tracemalloc.start()
        try:
            while not cursor['exhausted']:
                items, cursor = ep.page(plan, cursor, total,
                                        lambda o: ep.skeleton_at('ordered_pair', operations, o), size=ep.PAGE_MAX)
                seen += len(items)
                biggest = max(biggest, len(items))
                last = items[-1]['value'] if items else last
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(seen, total)
        self.assertEqual(last, (999, 999))
        self.assertLessEqual(biggest, ep.PAGE_MAX)
        self.assertLessEqual(ep.PAGE_MAX, ps.MAX_PAGE_ITEMS)
        self.assertLess(peak, 2_000_000)  # a materialized 1e6 list of tuples needs far more

    def test_cursor_beyond_total_is_rejected(self):
        plan = dict(id='STRESS', revision=1)
        cursor = dict(ep.new_cursor('STRESS', 1), nextOrdinal=str(10 ** 6 + 1))
        with self.assertRaises(ValueError):
            ep.page(plan, cursor, 10 ** 6, lambda o: o)


class IncrementalVsFullOnRealIndex(unittest.TestCase):
    def test_anchor_span_difference_blocks_performance_comparison(self):
        with TemporaryDirectory() as tmp:
            project = shutil.copytree(serve.PROJECT, Path(tmp) / 'project')
            incremental = model_loader.load(project)
            full = model_loader.load(project, full=True)
            anchor = next(iter(incremental.anchor_spans))
            incremental.anchor_spans[anchor] = dict(incremental.anchor_spans[anchor], startLine=999999)
            result = ps.compare_index_models(incremental, full)
            self.assertFalse(result['sections']['anchorSpans']['match'])
            self.assertFalse(result['performanceEvaluable'])

    def test_real_incremental_output_gates_performance_evaluation(self):
        with TemporaryDirectory() as tmp:
            project = shutil.copytree(serve.PROJECT, Path(tmp) / 'project')
            before = model_loader.load(project)
            source = project / 'rtl/sync_fifo.sv'
            source.write_bytes(source.read_bytes().replace(b'!full', b' full'))
            incremental = model_loader.load(project, previous=before)
            full = model_loader.load(project, full=True)
            check = ps.compare_index_models(incremental, full)
            self.assertTrue(check['contentMatch'])
            self.assertTrue(check['performanceEvaluable'])

    def test_stale_snapshot_is_not_evaluable_against_full(self):
        with TemporaryDirectory() as tmp:
            project = shutil.copytree(serve.PROJECT, Path(tmp) / 'project')
            before = model_loader.load(project)
            source = project / 'rtl/sync_fifo.sv'
            source.write_bytes(source.read_bytes().replace(b'!full', b' full'))
            full = model_loader.load(project, full=True)
            check = ps.compare_index_models(before, full)
            self.assertFalse(check['performanceEvaluable'])
            self.assertEqual(check['diagnostic'], 'incremental_mismatch')

    def test_cancel_keeps_previous_snapshot(self):
        import threading
        with TemporaryDirectory() as tmp:
            project = shutil.copytree(serve.PROJECT, Path(tmp) / 'project')
            before = model_loader.load(project)
            event = threading.Event()
            event.set()
            with self.assertRaises(source_index.IndexCancelled):
                model_loader.load(project, previous=before, cancel_event=event)
            self.assertTrue(before.snapshot_id)


if __name__ == '__main__':
    unittest.main()
