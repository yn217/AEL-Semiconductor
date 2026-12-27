"""Compatibility module. Implementation lives in sael.analysis.variant_diff."""
import sys
from sael.analysis import variant_diff as _implementation

sys.modules[__name__] = _implementation
