"""Compatibility module. Implementation lives in sael.server.wire_cache."""
import sys
from sael.server import wire_cache as _implementation

sys.modules[__name__] = _implementation
