"""Compatibility module. Implementation lives in sael.analysis.semantic_graph_workbench."""
import sys
from sael.analysis import semantic_graph_workbench as _implementation

sys.modules[__name__] = _implementation
