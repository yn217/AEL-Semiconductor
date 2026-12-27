"""Compatibility module. Implementation lives in sael.server.viewer_paths."""
import sys
from sael.server import viewer_paths as _implementation

sys.modules[__name__] = _implementation
