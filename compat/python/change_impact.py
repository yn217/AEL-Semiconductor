"""Compatibility module. Implementation lives in sael.analysis.change_impact."""
import sys
from sael.analysis import change_impact as _implementation

sys.modules[__name__] = _implementation
