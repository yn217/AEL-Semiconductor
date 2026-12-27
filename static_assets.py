"""Compatibility module. Implementation lives in sael.server.static_assets."""
import sys
from sael.server import static_assets as _implementation

sys.modules[__name__] = _implementation
