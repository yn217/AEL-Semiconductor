"""Compatibility module. Implementation lives in sael.server.code_viewer_view."""
import sys
from sael.server import code_viewer_view as _implementation

sys.modules[__name__] = _implementation
