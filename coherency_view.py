"""Compatibility module. Implementation lives in sael.core.coherency_view."""
import sys
from sael.core import coherency_view as _implementation

sys.modules[__name__] = _implementation
