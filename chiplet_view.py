"""Compatibility module. Implementation lives in sael.core.chiplet_view."""
import sys
from sael.core import chiplet_view as _implementation

sys.modules[__name__] = _implementation
