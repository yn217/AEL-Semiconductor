"""Compatibility module. Implementation lives in sael.analysis.compare_workbench."""
import sys
from sael.analysis import compare_workbench as _implementation

sys.modules[__name__] = _implementation
