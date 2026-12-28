from types import SimpleNamespace
import unittest
from sael.server.code_viewer_view import anchor_neighbors

class AnchorNeighborsTest(unittest.TestCase):
    def test_neighbors_skip_other_versions(self):
        rows = [dict(id=str(n), startLine=n, span=dict(startColumn=2), version=v)
                for n,v in ((1,"h"),(4,"old"),(8,"h"),(12,"h"))]
        model = SimpleNamespace(_code_view_anchor_index={"A": (rows, [1,4,8,12], [1,4,8,12])})
        self.assertEqual(anchor_neighbors(model,"A","h",5,9),
                         dict(before=dict(id="1",line=1,column=2),after=dict(id="12",line=12,column=2)))
        self.assertEqual(anchor_neighbors(model,"A","other",5,9), dict(before=None,after=None))
