import unittest
from sael.analysis.formal_control import (
    FormalCanceled, check_formal_cancel, formal_run_scope, request_formal_cancel,
)


class FormalControlTests(unittest.TestCase):
    def test_cancel_is_scoped_and_released(self):
        key = ("project", "scope", "model")
        with formal_run_scope(key):
            check_formal_cancel()
            self.assertFalse(request_formal_cancel(("other",)))
            self.assertTrue(request_formal_cancel(key))
            with self.assertRaises(FormalCanceled):
                check_formal_cancel()
        self.assertFalse(request_formal_cancel(key))
        check_formal_cancel()


if __name__ == "__main__":
    unittest.main()
