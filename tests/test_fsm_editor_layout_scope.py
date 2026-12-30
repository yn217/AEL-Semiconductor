"""Layout coordinates and unknown guards are independently checked for docs/73."""
import tests  # checkout bootstrap
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fsm_view_model as fsm


class LayoutScope(unittest.TestCase):
    def test_nonfinite_and_malformed_routes_are_stale(self):
        model = dict(id="F", states=[dict(id="A", initial=True)], transitions=[
            {"id": "T", "from": "A", "to": "A", "guard": " "}])
        layout = dict(fsmRef="F", layoutRevision=1, nodePositions={"A": dict(x=0, y=0)},
                      edgeRoutes={"T": [[1, 2]]}, viewport=dict(x=0, y=0, zoom=1))
        base = fsm.build_view(model, layout)
        self.assertEqual(base["layoutState"], "ready")
        self.assertIsNone(base["fsm"]["transitions"][0]["guard"])
        for bad in ([[0, float("nan")]], [[1]], [{"x": 0, "y": float("inf")}]):
            view = fsm.build_view(model, dict(layout, edgeRoutes={"T": bad}))
            self.assertEqual(view["layoutState"], "stale")
            self.assertEqual(view["semanticDigest"], base["semanticDigest"])
        moved = fsm.build_view(model, dict(layout, viewport=dict(x=9, y=8, zoom=2)))
        self.assertEqual(moved["semanticDigest"], base["semanticDigest"])


if __name__ == "__main__":
    unittest.main()
