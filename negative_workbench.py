"""Compatibility module. Implementation lives in sael.analysis.negative_workbench."""
import sys
from sael.analysis import negative_workbench as _implementation

sys.modules[__name__] = _implementation
