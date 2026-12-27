"""Compatibility module. Implementation lives in sael.analysis.spec_diff."""
import sys
from sael.analysis import spec_diff as _implementation

sys.modules[__name__] = _implementation
