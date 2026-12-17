from pathlib import Path
import sys
import tempfile
from threading import Event
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from source_index import Source, version, global_source_page, IndexCancelled


class GlobalSourcePagesTest(unittest.TestCase):
    def test_batch_order_resume_and_cancel(self):
        with tempfile.TemporaryDirectory() as folder:
            catalog, sources = [], {}
            for i in range(70):
                path = Path(folder) / f"{i}.sv"
                path.write_text("signal needle\n" if i in (34, 67) else "wire other;\n", encoding="utf8")
                key = f"ART-{i}"
                sources[key] = Source(path, version(path.stat()))
                catalog.append(dict(id=key, path=path.name, hash=sources[key].hash))
            first = global_source_page(catalog, sources, "needle")
            self.assertEqual(first["next"]["index"], 32)
            second = global_source_page(catalog, sources, "needle", **{
                "index": first["next"]["index"], **first["next"]["position"]})
            self.assertEqual(second["file"]["id"], "ART-34")
            third = global_source_page(catalog, sources, "needle", **{
                "index": second["next"]["index"], **second["next"]["position"]})
            self.assertIsNone(third["file"])
            fourth = global_source_page(catalog, sources, "needle", **{
                "index": third["next"]["index"], **third["next"]["position"]})
            self.assertEqual(fourth["file"]["id"], "ART-67")
            cancel = Event(); cancel.set()
            with self.assertRaises(IndexCancelled):
                global_source_page(catalog, sources, "needle", cancel=cancel)
