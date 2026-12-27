"""Compatibility module. Implementation lives in sael.analysis.structured_mutation."""
import sys
from sael.analysis import structured_mutation as _implementation

sys.modules[__name__] = _implementation
