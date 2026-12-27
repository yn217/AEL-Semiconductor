"""Compatibility module. Implementation lives in sael.core.ip_perspective_view."""
import sys
from sael.core import ip_perspective_view as _implementation

sys.modules[__name__] = _implementation
