"""Compatibility module. Implementation lives in sael.analysis.power_view."""
import sys
from sael.analysis import power_view as _implementation

sys.modules[__name__] = _implementation
