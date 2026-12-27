"""Compatibility module. Implementation lives in sael.analysis.spec_completeness_scope."""
import sys
from sael.analysis import spec_completeness_scope as _implementation

sys.modules[__name__] = _implementation
