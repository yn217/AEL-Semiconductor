"""Compatibility module. Implementation lives in sael.core.hwfw_view."""
import sys
from sael.core import hwfw_view as _implementation

sys.modules[__name__] = _implementation
