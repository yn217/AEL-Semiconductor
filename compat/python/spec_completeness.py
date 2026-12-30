"""Compatibility module. Implementation lives in sael.analysis.spec_completeness."""
import sys
from sael.analysis import spec_completeness as _implementation

sys.modules[__name__] = _implementation
