import unittest

from test_performance_contract_model import METRIC, WORKLOAD, WINDOW, MEAS
from sael.core.performance_scoped_catalog import performance_catalog


def check(records, **kw):
    args = dict(snapshot="S1", profile="P1", instance_path=["top"], anchor_ids={"A1"})
    args.update(kw)
    return performance_catalog(records, **args)


class PerformanceScopedCatalogTest(unittest.TestCase):
    def test_all_types_and_zero_remain_distinct_from_unknown(self):
        result = check([METRIC, WORKLOAD, WINDOW, MEAS])
        self.assertEqual(set(result["records"]), {"M1", "W1", "T1", "X1"})
        self.assertEqual(result["records"]["X1"]["value"], dict(state="known", value="0"))
        self.assertFalse(result["approved"])
        result["records"]["X1"]["value"]["value"] = "1"
        self.assertEqual(MEAS["value"]["value"], "0")

    def test_missing_metric_scope_or_anchor_does_not_judge_measurement(self):
        result = check([dict(METRIC, instancePath=["other"]), MEAS])
        self.assertEqual(result["checks"]["X1"]["status"], "unjudged")
        result = check([dict(METRIC, sourceAnchorRefs=["A2"]), MEAS])
        self.assertEqual(result["checks"]["X1"]["status"], "unjudged")
        self.assertEqual(check([METRIC], profile="P2")["records"], {})

    def test_unchecked_anchors_and_duplicate_ids(self):
        self.assertFalse(check([METRIC], anchor_ids=None)["anchorsChecked"])
        result = check([METRIC, METRIC, MEAS])
        self.assertEqual(result["checks"]["M1"]["status"], "invalid")
        self.assertEqual(result["checks"]["X1"]["status"], "unjudged")

    def test_decimal_quantity_is_preserved(self):
        result = check([dict(METRIC, limit=dict(state="known", value="1.5"))])
        self.assertEqual(result["checks"]["M1"]["status"], "valid")
        self.assertEqual(result["records"]["M1"]["limit"]["value"], "1.5")


if __name__ == "__main__":
    unittest.main()
