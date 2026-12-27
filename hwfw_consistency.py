"""Compatibility module. Implementation lives in sael.core.hwfw_consistency."""
import sys
from sael.core import hwfw_consistency as _implementation

sys.modules[__name__] = _implementation
