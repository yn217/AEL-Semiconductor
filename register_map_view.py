"""Compatibility module. Implementation lives in sael.core.register_map_view."""
import sys
from sael.core import register_map_view as _implementation

sys.modules[__name__] = _implementation
