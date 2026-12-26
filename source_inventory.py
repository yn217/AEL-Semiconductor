"""Compatibility module. Implementation lives in sael.source.source_inventory."""
import sys
from sael.source import source_inventory as _implementation

sys.modules[__name__] = _implementation
