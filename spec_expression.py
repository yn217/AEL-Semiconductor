"""Compatibility module. Implementation lives in sael.core.spec_expression."""
import sys
from sael.core import spec_expression as _implementation

sys.modules[__name__] = _implementation
