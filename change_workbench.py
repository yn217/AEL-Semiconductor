"""Compatibility module. Implementation lives in sael.analysis.change_workbench."""
import sys
from sael.analysis import change_workbench as _implementation

sys.modules[__name__] = _implementation
