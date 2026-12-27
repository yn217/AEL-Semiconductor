"""Compatibility module. Implementation lives in sael.analysis.operation_history."""
import sys
from sael.analysis import operation_history as _implementation

sys.modules[__name__] = _implementation
