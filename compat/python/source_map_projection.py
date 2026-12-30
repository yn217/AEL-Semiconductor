"""Compatibility module. Implementation lives in sael.source.source_map_projection."""
import sys
from sael.source import source_map_projection as _implementation

sys.modules[__name__] = _implementation
