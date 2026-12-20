import tempfile
import threading
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import patch

import source_index as index


class SharedVerificationTests(unittest.TestCase):
    def test_shared_verification_and_independent_cancellation(self):
        for cancel_owner in (False, True):
            with self.subTest(cancel_owner=cancel_owner), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "rtl.sv"
                path.write_bytes(b"module m; endmodule\n")
                source = index.open_source(path)
                entered, waiting, release = (threading.Event() for _ in range(3))
                owner_cancel, live_cancel = threading.Event(), threading.Event()
                calls, results, errors = [], [], []
                original = index._build_verified_source

                class ObservedFuture(Future):
                    def result(self, *args, **kwargs):
                        waiting.set()
                        return super().result(*args, **kwargs)

                def build(*args):
                    calls.append(1)
                    if len(calls) == 1:
                        entered.set()
                        if not release.wait(5):
                            raise TimeoutError()
                    if args[-1].is_set():
                        raise index.IndexCancelled("canceled")
                    return original(*args)

                def run(cancel):
                    try:
                        results.append(index._verified_source(path, source.stamp, source, cancel))
                    except index.IndexCancelled as error:
                        errors.append(error)

                with patch("concurrent.futures.Future", ObservedFuture), patch.object(index, "_build_verified_source", build):
                    first = threading.Thread(target=run, args=(owner_cancel,))
                    second = threading.Thread(target=run, args=(live_cancel,))
                    first.start()
                    self.assertTrue(entered.wait(5))
                    second.start()
                    try:
                        self.assertTrue(waiting.wait(5))
                        if cancel_owner:
                            owner_cancel.set()
                    finally:
                        release.set()
                        first.join(5)
                        second.join(5)
                self.assertFalse(first.is_alive() or second.is_alive())
                self.assertEqual(len(calls), 2 if cancel_owner else 1)
                self.assertEqual(len(errors), int(cancel_owner))
                self.assertEqual(len(results), 1 if cancel_owner else 2)
                self.assertTrue(all(result is source for result in results))


if __name__ == "__main__":
    unittest.main()
