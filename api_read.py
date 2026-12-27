"""Compatibility module. Implementation lives in sael.server.api_read."""
import sys
from sael.server import api_read as _implementation

sys.modules[__name__] = _implementation
