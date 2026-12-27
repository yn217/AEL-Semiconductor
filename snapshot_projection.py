"""Compatibility module. Implementation lives in sael.source.snapshot_projection."""
import sys
from sael.source import snapshot_projection as _implementation

sys.modules[__name__] = _implementation
