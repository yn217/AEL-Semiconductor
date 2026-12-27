"""Compatibility module. Implementation lives in sael.core.exploration_queue."""
import sys
from sael.core import exploration_queue as _implementation

sys.modules[__name__] = _implementation
