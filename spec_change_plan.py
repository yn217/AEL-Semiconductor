"""Compatibility module. Implementation lives in sael.analysis.spec_change_plan."""
import sys
from sael.analysis import spec_change_plan as _implementation

sys.modules[__name__] = _implementation
