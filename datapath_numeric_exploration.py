"""Compatibility module. Implementation lives in sael.analysis.datapath_numeric_exploration."""
import sys
from sael.analysis import datapath_numeric_exploration as _implementation

sys.modules[__name__] = _implementation
