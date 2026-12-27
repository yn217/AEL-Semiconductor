"""Compatibility module. Implementation lives in sael.core.completion_gate."""
import sys
from sael.core import completion_gate as _implementation

sys.modules[__name__] = _implementation
