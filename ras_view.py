"""Compatibility module. Implementation lives in sael.core.ras_view."""
import sys
from sael.core import ras_view as _implementation

sys.modules[__name__] = _implementation
