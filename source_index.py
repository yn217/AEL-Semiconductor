"""Compatibility module. Implementation lives in sael.source.source_index."""
import sys
from sael.source import source_index as _implementation

sys.modules[__name__] = _implementation
