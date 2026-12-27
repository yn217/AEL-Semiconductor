"""Compatibility module. Implementation lives in sael.core.backpressure."""
import sys
from sael.core import backpressure as _implementation

sys.modules[__name__] = _implementation
