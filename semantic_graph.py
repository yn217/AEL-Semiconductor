"""Compatibility module. Implementation lives in sael.analysis.semantic_graph."""
import sys
from sael.analysis import semantic_graph as _implementation

sys.modules[__name__] = _implementation
