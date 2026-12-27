"""Compatibility module. Implementation lives in sael.server.browse."""
import sys
from sael.server import browse as _implementation

sys.modules[__name__] = _implementation
