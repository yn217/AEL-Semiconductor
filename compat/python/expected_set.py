"""Compatibility module. Implementation lives in sael.core.expected_set."""
import sys
from sael.core import expected_set as _implementation

sys.modules[__name__] = _implementation
