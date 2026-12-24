import unittest
from random import Random
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock, Thread
from unittest.mock import patch

from browse import BrowseIndex


def target(key, artifact):
    return {"anchor": {"id": key, "valid": True, "artifact": artifact,
            "snapshot": {"span": {"startLine": 1, "startColumn": 1,
                                  "endLine": 1, "endColumn": 3}}}}


class ImpactRangeLockTests(unittest.TestCase):
    def test_grouping_releases_range_lock_and_can_retry(self):
        index = BrowseIndex([])
        impact = {"targets": [target("A", "RTL-A")], "_rangeLock": Lock()}
        entered, release = Event(), Event()
        def fail(_):
            entered.set()
            if not release.wait(5):
                raise TimeoutError("test release")
            raise ValueError("invalid source")
        with patch.object(index, "_group_range_anchors", side_effect=fail):
            with ThreadPoolExecutor(max_workers=1) as pool:
                result = pool.submit(index.prepare_ranges, impact)
                try:
                    self.assertTrue(entered.wait(5))
                    acquired = impact["_rangeLock"].acquire(timeout=1)
                    if acquired:
                        impact["_rangeLock"].release()
                    self.assertTrue(acquired, "range lock must remain available")
                finally:
                    release.set()
                with self.assertRaisesRegex(ValueError, "invalid source"):
                    result.result(timeout=5)
        index.prepare_ranges(impact, "RTL-A")
        self.assertEqual(impact["activeCount"], 1)
        self.assertIn("RTL-A", impact["rangeIndexes"])

    def test_empty_and_multiple_artifacts_publish(self):
        index = BrowseIndex([])
        for targets, expected in (([], 0), ([target("A", "RTL-A"), target("B", "RTL-B")], 2)):
            impact = {"targets": targets, "_rangeLock": Lock()}
            done = Event()
            def build():
                index.prepare_ranges(impact)
                done.set()
            Thread(target=build, daemon=True).start()
            self.assertTrue(done.wait(3), "range preparation must terminate")
            self.assertEqual(impact["activeCount"], expected)
            self.assertEqual(impact["rangeIndexes"], {})
            index.prepare_ranges(impact, "RTL-A")
            self.assertEqual(len(impact["rangeIndexes"]), int(expected > 0))
            if expected:
                index.prepare_ranges(impact, "RTL-B")
                self.assertEqual(len(impact["rangeIndexes"]), 2)

    def test_build_does_not_hold_shared_cache_lock(self):
        index = BrowseIndex([])
        entered, release, done = Event(), Event(), Event()
        class SlowTargets:
            def __iter__(self):
                entered.set()
                if not release.wait(3):
                    raise TimeoutError("test release")
                return iter([target("A", "RTL-A")])
        impact = {"targets": SlowTargets(), "_rangeLock": Lock()}
        def build():
            index.prepare_ranges(impact)
            done.set()
        Thread(target=build, daemon=True).start()
        self.assertTrue(entered.wait(3))
        acquired = index.impact_lock.acquire(timeout=1)
        if acquired:
            index.impact_lock.release()
        release.set()
        self.assertTrue(acquired, "other requests must retain access to the shared cache")
        self.assertTrue(done.wait(3))

    def test_artifact_build_does_not_block_other_artifacts(self):
        index = BrowseIndex([])
        impact = {"targets": [target("A", "RTL-A"), target("B", "RTL-B")],
                  "_rangeLock": Lock()}
        entered, release, done = Event(), Event(), Event()
        original = index._paint_index
        def paint(anchors):
            if anchors[0]["artifact"] == "RTL-A":
                entered.set()
                if not release.wait(3):
                    raise TimeoutError("test release")
            return original(anchors)
        with patch.object(index, "_paint_index", side_effect=paint):
            worker = Thread(target=lambda: index.prepare_ranges(impact, "RTL-A"), daemon=True)
            worker.start()
            self.assertTrue(entered.wait(3))
            def other():
                index.prepare_ranges(impact)
                index.prepare_ranges(impact, "RTL-B")
                done.set()
            Thread(target=other, daemon=True).start()
            try:
                self.assertTrue(done.wait(1), "other artifacts must remain responsive")
                self.assertIn("RTL-B", impact["rangeIndexes"])
            finally:
                release.set()
                worker.join(3)
            self.assertIn("RTL-A", impact["rangeIndexes"])

    def test_paint_windows_match_independent_union(self):
        rng = Random(42)
        anchors = []
        for i in range(250):
            line, col = rng.randrange(1, 90), rng.randrange(1, 60)
            end = (line, col + rng.randrange(1, 9)) if i % 4 else (line + 2, 5)
            anchors.append(dict(id=f"A-{i}", valid=True, artifact="RTL-A",
                snapshot=dict(span=dict(startLine=line, startColumn=col,
                                        endLine=end[0], endColumn=end[1]))))
        union = []
        for anchor in sorted(anchors, key=lambda a: (a["snapshot"]["span"]["startLine"],
                                                     a["snapshot"]["span"]["startColumn"])):
            span = anchor["snapshot"]["span"]
            start = span["startLine"], span["startColumn"]
            end = span["endLine"], span["endColumn"]
            if union and start <= union[-1][1]:
                union[-1][1] = max(union[-1][1], end)
            else:
                union.append([start, end, anchor["id"]])
        index = BrowseIndex([dict(id="REQ-A", kind="Requirement", sourceAnchors=[])])
        impact = {"targets": [{"anchor": a} for a in anchors], "_rangeLock": Lock()}
        with patch.object(index, "implementation", return_value=impact):
            for line in range(1, 95):
                result = index.impact_ranges("REQ-A", "RTL-A", line, line,
                                             column_first=15, column_last=40)
                actual = {(a["id"], tuple(a["snapshot"]["span"][k] for k in
                          ("startLine", "startColumn", "endLine", "endColumn"))) for a in result}
                expected = {(aid, (*start, *end)) for start, end, aid in union
                            if start < (line, 40) and end > (line, 15)}
                self.assertEqual(actual, expected)
            for first, last in ((1, 1), (10, 25), (50, 75), (85, 94)):
                for columns in (None, 5, 20, 60):
                    result = index.impact_ranges("REQ-A", "RTL-A", first, last, columns=columns)
                    positions = [tuple(a["snapshot"]["span"][k] for k in
                                       ("startLine", "startColumn", "endLine", "endColumn")) for a in result]
                    self.assertEqual(positions, sorted(positions))
                    actual = {(a["id"], tuple(a["snapshot"]["span"][k] for k in
                              ("startLine", "startColumn", "endLine", "endColumn"))) for a in result}
                    expected = {(aid, (*start, *end)) for start, end, aid in union
                                if end[0] >= first and start[0] <= last
                                and (columns is None or start[0] != end[0] or start[1] <= columns)}
                    self.assertEqual(actual, expected)
