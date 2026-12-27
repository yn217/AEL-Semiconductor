"""Compatibility module. Implementation lives in sael.core.bit_mapping."""
import sys
from sael.core import bit_mapping as _implementation

sys.modules[__name__] = _implementation
