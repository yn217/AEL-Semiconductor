"""Compatibility module. Implementation lives in sael.source.source_diff."""
import sys
from sael.source import source_diff as _implementation

sys.modules[__name__] = _implementation
