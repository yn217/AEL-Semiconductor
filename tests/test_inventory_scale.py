import random
from collections import OrderedDict
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import source_inventory as inventory
from api_read import View
from source_index import Changed, open_source


class InventoryScaleTests(unittest.TestCase):
    def test_snapshot_groups_only_valid_requirement_anchors_by_artifact(self):
        span = dict(startLine=1, startColumn=1, endLine=1, endColumn=4)
        records = {
            'R': dict(kind='Requirement', sourceAnchors=['A', 'B', 'C', 'missing', 'D']),
            'A': dict(kind='Anchor', artifact='S1', snapshot=dict(span=span)),
            'B': dict(kind='Anchor', artifact='S2', snapshot=dict(span=span)),
            'C': dict(kind='Anchor', artifact='S1', valid=False, snapshot=dict(span=span)),
            'D': dict(kind='Anchor', artifact='S1', snapshot=dict(span={'startLine': True})),
            'E': dict(kind='Anchor', artifact='S1', snapshot=dict(span=span)),
        }
        grouped = View._inventory_spans(records)
        self.assertEqual(dict(grouped), {'S1': [('A', span)], 'S2': [('B', span)]})

    def test_interval_mark_matches_full_scan_including_empty_cells(self):
        rng = random.Random(18)
        units = [dict(startLine=n, endLine=n, startColumn=5, endColumn=5 if n % 3 == 0 else 12)
                 for n in range(1, 200)]
        anchors = []
        for n in range(150):
            line = rng.randrange(1, 200)
            anchors.append((str(n), dict(startLine=line, startColumn=rng.randrange(1, 6),
                endLine=line + rng.randrange(3), endColumn=rng.randrange(6, 16))))
        for unit, result in zip(units, inventory.mark(units, anchors)):
            covering = sorted({ref for ref, span in anchors if inventory._covers(span, unit)})
            touching = sorted({ref for ref, span in anchors if inventory._touches(span, unit)})
            self.assertEqual(result['anchorRefs'], covering or touching)
            self.assertEqual(result['disposition'], 'extracted' if covering else 'partial' if touching else 'unprocessed')

    def test_large_source_is_windowed_cached_and_rechecked(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'spec.md'
            path.write_text(''.join(f'# Heading {i} ' + 'x' * 7000 + '\n' for i in range(410)), encoding='utf8')
            source = open_source(path)
            view = View.__new__(View)
            view.records = {}
            view.inventory_spans = {}
            view.inventory_lock = threading.Lock()
            view.inventory_cache = OrderedDict()
            view.inventory_builds = {}
            view.inventory_slots = threading.BoundedSemaphore(2)
            with patch.object(inventory, 'build_paged', wraps=inventory.build_paged) as build:
                first = view._source_inventory('ART-SPEC', source)
                self.assertEqual(first['unitCount'], 410)
                self.assertIs(view._source_inventory('ART-SPEC', source), first)
                self.assertEqual(build.call_count, 1)
            path.write_text('changed', encoding='utf8')
            with self.assertRaises(Changed):
                view._source_inventory('ART-SPEC', source)


if __name__ == '__main__':
    unittest.main()
