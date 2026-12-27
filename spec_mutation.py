"""Compatibility module. Implementation lives in sael.analysis.spec_mutation."""
import sys
from sael.analysis import spec_mutation as _implementation

sys.modules[__name__] = _implementation
