"""Compatibility module. Implementation lives in sael.source.source_queue."""
import sys
from sael.source import source_queue as _implementation

sys.modules[__name__] = _implementation
