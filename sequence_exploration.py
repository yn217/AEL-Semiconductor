"""Compatibility module. Implementation lives in sael.analysis.sequence_exploration."""
import sys
from sael.analysis import sequence_exploration as _implementation

sys.modules[__name__] = _implementation
