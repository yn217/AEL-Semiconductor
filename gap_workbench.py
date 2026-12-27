"""Compatibility module. Implementation lives in sael.analysis.gap_workbench."""
import sys
from sael.analysis import gap_workbench as _implementation

sys.modules[__name__] = _implementation
