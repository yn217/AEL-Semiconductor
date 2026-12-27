"""Compatibility module. Implementation lives in sael.analysis.register_map_exploration."""
import sys
from sael.analysis import register_map_exploration as _implementation

sys.modules[__name__] = _implementation
